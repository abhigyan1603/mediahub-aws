# MediaHub: a scalable media upload and processing platform on AWS

![Architecture](docs/MediaHub_Architecture.png)

MediaHub is a web application where users upload images, documents or short media files. Each file is stored in S3, processed in the background, and listed in a dashboard with its status and extracted metadata. The administrator gets an email for every upload. The web tier runs on several servers behind a load balancer and scales automatically.

The whole environment is described in **one CloudFormation (SAM) template**, so it can be created and deleted with one command. It was built for a cloud computing lab and covers EC2, EBS, S3, Lambda, SNS, SQS, IAM, VPC, DynamoDB, ElastiCache, Elastic Load Balancing and Auto Scaling.

## Features

- **Direct-to-S3 uploads** with presigned URLs, so web servers never carry file traffic.
- **Event-driven processing:** S3 to SNS to (email and SQS) to Lambda, with retries and a **dead-letter queue**.
- **Metadata extraction:** image width and height, text line and word counts, PDF page estimate, file size.
- **DynamoDB** table with a `status-index` so failed files can be queried without a scan.
- **Redis cache-aside** (ElastiCache) for the dashboard, with automatic fallback to DynamoDB.
- **Load balanced and auto scaled:** Application Load Balancer, health checks, 2 to 4 EC2 instances across two Availability Zones, target tracking at 40% CPU.
- **Security:** custom VPC, chained security groups, least-privilege IAM roles, encrypted private buckets with a TLS-only policy, Session Manager instead of SSH keys.
- **Monitoring:** CloudWatch dashboard and a dead-letter queue alarm.

## How an upload flows

1. The browser asks the web server for an upload URL. The server records a `PENDING` item in DynamoDB and returns a presigned S3 URL.
2. The browser uploads the file straight to the S3 uploads bucket.
3. S3 publishes an event to an SNS topic, which emails the administrator and puts a message on an SQS queue.
4. A Lambda function reads the queue, extracts metadata, writes a JSON report to the processed bucket and sets the item to `COMPLETED`.
5. On failure the item is set to `FAILED` and the message is retried. After three failed receives it moves to the dead-letter queue and a CloudWatch alarm fires.
6. The dashboard reads from Redis first and falls back to DynamoDB.

## AWS services

| Area | Services |
|---|---|
| Compute and scaling | EC2, Auto Scaling, Application Load Balancer, Lambda |
| Storage | S3 (uploads and processed buckets), EBS |
| Messaging | SNS, SQS, dead-letter queue |
| Data | DynamoDB, ElastiCache (Redis) |
| Network and security | VPC, subnets, security groups, IAM, Systems Manager Session Manager |
| Operations | CloudFormation / SAM, CloudWatch |

## Repository layout

```
.
├── template.yaml          # deployable template (generated, do not edit by hand)
├── template.base.yaml     # template source; the web app is embedded from src/webapp/app.py
├── build_template.py      # regenerates template.yaml after editing the web app
├── src/
│   ├── processor/app.py   # Lambda function that analyses uploads
│   └── webapp/app.py      # web server that runs on every EC2 instance
├── tests/                 # unit tests with simulated AWS services (moto)
├── docs/
│   ├── DEPLOYMENT_GUIDE.md
│   ├── TESTING_GUIDE.md
│   ├── DEMO_VIDEO_SCRIPT.md
│   ├── MediaHub_Architecture.png / .svg
│   ├── submission/        # proposal, report and slides
│   └── screenshots/       # evidence screenshots
└── .github/workflows/ci.yml
```

## Quick start

Requirements: an AWS account (region `us-east-1`), AWS CLI and SAM CLI configured (`aws sts get-caller-identity` works), and a folder outside OneDrive on Windows.

```bash
sam build
sam deploy --stack-name mediahub --region us-east-1 \
  --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM --resolve-s3 \
  --no-confirm-changeset --no-fail-on-empty-changeset \
  --parameter-overrides AlertEmail=you@example.com
```

On Windows PowerShell, type the `sam deploy` command as a single line. Then:

1. Confirm the SNS subscription email.
2. Wait 3 to 5 minutes for the servers to become healthy (EC2, Target Groups).
3. Read the site address from the stack outputs:
   ```bash
   aws cloudformation describe-stacks --stack-name mediahub \
     --query "Stacks[0].Outputs[?OutputKey=='AppUrl'].OutputValue" --output text
   ```

Parameters: `AlertEmail` (required), `InstanceType` (default `t3.micro`), `EnableCache` (`true` or `false`), `CpuTarget` (default 40).

The full walkthrough is in [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md), and the test plan with screenshot checklist is in [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md).

## Run the tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests
cfn-lint template.yaml
```

The tests run the Lambda function and the web server against simulated AWS services. They do not need an AWS account. They do not cover the EC2 boot script, the load balancer, Auto Scaling or Redis, which need a real deployment.

After editing `src/webapp/app.py`, run `python build_template.py` to refresh `template.yaml`. The CI workflow checks that the two are in sync.

## Cost

The load balancer, EC2 servers and the Redis node bill by the hour, roughly a few cents per hour in total. Check current AWS prices, and delete the stack when you are done.

## Cleanup

1. Empty both S3 buckets (they are versioned, so use the console **Empty** button).
2. Delete the stack:
   ```bash
   sam delete --stack-name mediahub --region us-east-1 --no-prompts
   ```
3. Delete any EBS snapshot you created by hand.

## Limitations

- Web servers are in public subnets (restricted by security groups) to avoid NAT gateway cost. Production should use private subnets with NAT or VPC endpoints.
- HTTP only and no user login.
- A single Redis node, and the cache can show a status up to 30 seconds late.
- The processor extracts metadata and writes a report. It does not generate thumbnails.

## Documentation and submission files

| File | Purpose |
|---|---|
| [docs/DEPLOYMENT_GUIDE.md](docs/DEPLOYMENT_GUIDE.md) | Deploy, demo script, viva questions, cleanup, troubleshooting |
| [docs/TESTING_GUIDE.md](docs/TESTING_GUIDE.md) | Tests, where to click, when to take screenshots |
| [docs/DEMO_VIDEO_SCRIPT.md](docs/DEMO_VIDEO_SCRIPT.md) | Shot list and narration for the demo video |
| [docs/submission/](docs/submission) | Project proposal, project report and presentation |

## License

MIT. See [LICENSE](LICENSE).
