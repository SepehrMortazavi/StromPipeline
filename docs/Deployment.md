# Deployment

## Configuration

| Variable | Default | Meaning |
| :-- | :-- | :-- |
| `STROM_DB_HOST` | `localhost` | Database server |
| `STROM_DB_PORT` | `5432` | Port |
| `STROM_DB_NAME` | `strom` | Database |
| `STROM_DB_USER` | `strom` | User |
| `STROM_DB_PASSWORD` | empty | Password |
| `STROM_DB_SSLMODE` | `prefer` | Encryption of the connection, `require` on AWS |
| `STROM_LANDING_URI` | `landing` | Folder or S3 location |
| `STROM_JSON_LOGS` | `false` | Write logs as JSON lines |

## Commands

| Command | Purpose |
| :-- | :-- |
| `strom run` | Load the last three complete days, then build and test the models |
| `strom run --start 2026-01-01 --end 2026-03-31` | Load a given period |
| `strom run --sample` | Use synthetic data. Keep it in a separate database |
| `strom replay` | Load all files of the landing zone again |
| `strom report` | Write the HTML report |
| `strom migrate` | Create or update the raw tables |

The exit code is zero only if the load and all data tests were successful.

## GitHub Actions

1. Open *Settings, Pages* and choose *GitHub Actions* as the source.
2. Start the workflow *Daily report* once by hand. After that it runs every morning.

GitHub pauses schedules in public repositories after 60 days without activity. A click in the *Actions* tab starts them again.

## AWS

```mermaid
flowchart LR
    S[EventBridge Scheduler<br>daily at 6:30] --> T[ECS Fargate task]
    R[ECR<br>container image] --> T
    M[Secrets Manager<br>database password] --> T
    T --> B[(S3<br>landing zone)]
    T --> D[(RDS PostgreSQL<br>private subnet)]
    T --> W[CloudWatch Logs]
    T -- failed run --> E[EventBridge rule] --> N[SNS email]
```

You need an AWS account, Terraform and a private S3 bucket for the Terraform state.

```bash
cd infra
cp example.tfvars my.tfvars        # enter your email address
terraform init -backend-config="bucket=YOUR-STATE-BUCKET" -backend-config="region=eu-central-1"
terraform apply -var-file=my.tfvars
```

Then connect GitHub:

1. Enter the outputs `github_role_arn` and `image_repository` as the repository variables `AWS_ROLE_ARN` and `ECR_REPOSITORY`. They are not secret. GitHub receives short lived credentials, so no access key is stored.
2. Start the workflow *Deploy to AWS*. It builds and pushes the image.
3. Confirm the email subscription for alerts.
4. Start the first run with the command from the output `run_now`.

**Cost.** The database is the only part that costs a relevant amount, because it runs all day. The task runs for a few minutes per day. A budget warning is part of the stack, with a limit of 25 USD per month by default. Check the current prices for your region before you start.

**Remove everything.** Set `deletion_protection` to `false`, apply, empty the landing bucket and run `terraform destroy`.

## When a run fails

1. Read the last entry in `ops.pipeline_runs`. The column `error` contains the reason.
2. For a failed data test, look at the table with the name of the test in the schema `failures`. It contains the affected rows.
3. For a contract error, compare the file in the landing zone with the previous one. The API has probably changed.
4. After the fix, run the same window again. Repeating a run is always safe.
