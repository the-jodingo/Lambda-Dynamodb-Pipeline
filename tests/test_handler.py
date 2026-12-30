"""Run with: python3 -m unittest discover tests   (no AWS account or packages needed)"""
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).parent.parent
sys.modules["boto3"] = MagicMock()
os.environ["TABLE_NAME"] = "orders"
sys.path.insert(0, str(ROOT / "src"))
import handler  # noqa: E402

HEADER = "order_id,customer,product,quantity,unit_price\n"


class HandlerTest(unittest.TestCase):
    def run_file(self, text, key="incoming/orders.csv"):
        handler.s3 = MagicMock()
        handler.table = MagicMock()
        handler.s3.get_object.return_value["Body"].read.return_value = text.encode()
        event = {"Records": [{"s3": {"bucket": {"name": "b"}, "object": {"key": key}}}]}
        result = handler.lambda_handler(event, None)[0]
        batch = handler.table.batch_writer.return_value.__enter__.return_value
        return result, [c.kwargs["Item"] for c in batch.put_item.call_args_list]

    def test_saves_a_good_row_with_its_total(self):
        result, items = self.run_file(HEADER + "A1,Ana,Helmet,2,49.99\n")
        self.assertEqual((result["saved"], result["rejected"]), (1, 0))
        self.assertEqual(items[0]["total"], Decimal("99.98"))
        handler.s3.put_object.assert_not_called()

    def test_bad_rows_are_set_aside_and_good_rows_still_saved(self):
        bad = ["A2,Ana,Helmet,two,5", "A3,Ana,Helmet,0,5", ",Ana,Helmet,1,5", "A4,Ana,Helmet,1,NaN",
               "A5,Ana,Helmet,1,1.999", "A6,Ana,Helmet,1,5,extra", "A7,Ana", "A8,Ana,Helmet,1,Infinity"]
        result, items = self.run_file(HEADER + "\n".join(["A1,Ana,Helmet,1,5", *bad]))
        self.assertEqual((result["saved"], result["rejected"]), (1, len(bad)))
        self.assertEqual(handler.s3.put_object.call_args.kwargs["Key"], "rejected/orders.csv")

    def test_missing_column_fails_the_whole_file(self):
        with self.assertRaisesRegex(ValueError, "missing columns: unit_price"):
            self.run_file("order_id,customer,product,quantity\nA1,Ana,Helmet,1\n")

    def test_file_names_with_spaces_are_decoded(self):
        result, _ = self.run_file(HEADER, key="incoming/my+orders%281%29.csv")
        self.assertEqual(result["file"], "incoming/my orders(1).csv")

    def test_sample_files_behave_as_the_readme_says(self):
        result, _ = self.run_file((ROOT / "sample/orders.csv").read_text())
        self.assertEqual((result["saved"], result["rejected"]), (5, 2))
        with self.assertRaises(ValueError):
            self.run_file((ROOT / "sample/broken.csv").read_text())


if __name__ == "__main__":
    unittest.main()
