# Lambda DynamoDB Pipeline

Upload a CSV file of orders, and a few seconds later the orders are in a database. No servers to run, and nothing to start by hand.

![Animated architecture diagram: a CSV uploaded to S3 starts a Lambda function, which saves good rows to DynamoDB, bad rows to a rejected folder, and sends failed files to an SQS queue](docs/architecture.drawio.svg)

## What it is

A small serverless data pipeline on AWS, built with Terraform and Python:

1. **You upload** a CSV file to the `incoming/` folder of an S3 bucket.
2. **S3 starts a Lambda function** as soon as the file arrives.
3. **Good rows are saved** to a DynamoDB table, with the order total worked out.
4. **Bad rows are set aside** in the `rejected/` folder, each with the reason it failed.
5. **If the whole file can't be read**, Lambda retries twice, then sends the details to an SQS queue so the failure isn't lost.

## Why it exists

Many teams still receive data as files: orders from a shop, exports from a supplier, readings from a device. Someone then has to load them by hand, or a server runs all day waiting for them.

This project shows a simpler way, and it's small enough to read in one sitting. It teaches:

- **Event-driven design:** the upload itself starts the work, so you only pay when a file arrives.
- **Handling bad data:** one bad row doesn't block the good ones, and nothing disappears silently.
- **Safe retries:** each order is saved under its `order_id`, so processing a file twice doesn't create duplicates.
- **Least privilege:** the function can only touch the folders, table, queue and logs it needs.
- **Infrastructure as code:** one command builds everything, and one command removes it.

## Before you start

You need:

- [Terraform](https://developer.hashicorp.com/terraform/install) 1.7 or newer
- [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) version 2
- An AWS account, with permission to create S3, Lambda, DynamoDB, SQS, IAM and CloudWatch resources
- Python 3.9 or newer, only to run the tests

**Cost:** everything here is pay-per-use, so trying the sample files should cost close to nothing. Follow step 7 when you finish.

## Step by step

The commands are for macOS, Linux or WSL.

### 1. Get the code

```bash
git clone https://github.com/the-jodingo/Lambda-Dynamodb-Pipeline.git
cd Lambda-Dynamodb-Pipeline
```

### 2. Try the tests (no AWS account needed)

```bash
python3 -m unittest discover tests
```

It should end with `OK`.

### 3. Sign in to AWS

```bash
aws configure
aws sts get-caller-identity
```

The second command should print your account number. If you use SSO, sign in with `aws sso login` instead of `aws configure`.

### 4. Build it

```bash
cd terraform
terraform init
terraform apply
```

Read the plan (11 resources to add), then type `yes`. It uses `us-east-1`; for another region, add `-var region=eu-west-1` here and in step 7, and add `--region eu-west-1` to the `aws` commands below.

### 5. Send a file through

Stay in the `terraform` folder:

```bash
BUCKET=$(terraform output -raw bucket)
TABLE=$(terraform output -raw table)

aws s3 cp ../sample/orders.csv "s3://$BUCKET/incoming/"
```

Wait about 10 seconds, then look in the table:

```bash
aws dynamodb scan --table-name "$TABLE" \
  --query 'Items[].[order_id.S, product.S, quantity.N, total.N]' --output table
```

The sample has 7 orders. You should see 5 of them (the order may differ):

```text
|  1001|  Trail helmet  |  1 |  89.99  |
|  1002|  Bike pump     |  2 |  49.00  |
|  1003|  Inner tube    |  4 |  29.00  |
|  1005|  Water bottle  |  3 |  36.00  |
|  1007|  Bike light    |  1 |  34.95  |
```

The other 2 were written with mistakes on purpose. See why they were rejected:

```bash
aws s3 cp "s3://$BUCKET/rejected/orders.csv" -
```

```text
order_id,customer,product,quantity,unit_price,error
1004,Dan Silva,Gloves,two,19.99,quantity and unit_price must be numbers
1006,Femi Ade,,1,45.00,product is empty
```

### 6. See what happens when a file fails

`broken.csv` is missing two columns, so none of it can be used:

```bash
aws s3 cp ../sample/broken.csv "s3://$BUCKET/incoming/"
aws logs tail "$(terraform output -raw log_group)" --since 10m
```

The logs show the error. Lambda waits between its two retries, so after about 5 minutes the failure reaches the queue:

```bash
aws sqs receive-message --queue-url "$(terraform output -raw failed_queue_url)"
```

### 7. Clean up

```bash
terraform destroy
```

This deletes everything it created, **including the uploaded files and saved orders**.

## Use your own data

Files must end in `.csv`, go in `incoming/`, and have these columns:

| Column | Rule |
|---|---|
| `order_id` | Unique. Sending the same one again replaces the saved order. |
| `customer`, `product` | Required, up to 200 characters |
| `quantity` | Whole number, 1 to 1,000,000 |
| `unit_price` | Above 0, up to 1,000,000, with at most 2 decimal places |

To change the rules, edit `parse_row` in [`src/handler.py`](src/handler.py), run the tests, then run `terraform apply` again.

## What's in the repo

```text
├── src/handler.py        The Lambda function
├── tests/                Python tests
├── sample/               One file with a few bad rows, one that fails completely
├── terraform/            All the AWS resources, and a test that needs no account
└── docs/                 The architecture diagram
```

The diagram is one draw.io file. Open `docs/architecture.drawio.svg` at [app.diagrams.net](https://app.diagrams.net) to edit it.

## If something goes wrong

| Problem | Try this |
|---|---|
| `No valid credential sources found` | Sign in to AWS again (step 3). |
| `AccessDenied` during `terraform apply` | Your AWS user is missing one of the permissions listed under "Before you start". |
| The table is empty | Wait a few more seconds, check that the file is in `incoming/` and ends in lowercase `.csv`, then read the logs (step 6). |
| `BUCKET` or `TABLE` is empty | Run the step 5 commands from inside the `terraform` folder. |

## Before using this for real work

This is a learning project. For production, store the Terraform state remotely, add an alarm on the failed-files queue, turn on S3 versioning, and remove `force_destroy` from the bucket.
