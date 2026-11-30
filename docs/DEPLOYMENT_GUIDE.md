# MediaHub: Deployment, Demo and Viva Guide

A scalable media upload and processing platform on AWS, built from the lab plan: EC2, S3, Lambda, EBS, SNS, SQS, IAM, VPC, DynamoDB, ElastiCache, Auto Scaling and a Load Balancer. One CloudFormation (SAM) template creates everything.

## 1. What you are deploying

```
Browser -> Application Load Balancer (2 public subnets, 2 AZs)
              |
        Auto Scaling Group: 2-4 EC2 web servers (+ 10 GB EBS volume each)
              |   |                  |
   presigned  |   +-- Redis cache <--+   ElastiCache (private subnets)
   upload URL |                      |
              v                      v
        S3 uploads bucket        DynamoDB MediaHubTable
              | object created        ^
              v                       |
        SNS topic --> Email           |
              |                       |
              v                       |
        SQS queue --> Lambda ---------+--> S3 processed bucket (JSON report)
              | 3 failed receives
              v
        SQS dead-letter queue --> CloudWatch alarm
```

**What the app does.** Users upload a file in the browser. The file goes straight to S3 through a presigned URL. S3 notifies SNS, which emails you and puts a message on an SQS queue. A Lambda function reads the queue, extracts metadata (image width and height, text word count, PDF page estimate, size), writes a JSON report to the processed bucket, and marks the DynamoDB record COMPLETED. Unsupported file types are marked FAILED and end up in the dead-letter queue. The dashboard reads from Redis first and falls back to DynamoDB.

**Two design choices to know about** (say them honestly in the viva):

- The web servers sit in **public subnets** (their security group accepts traffic only from the load balancer). This avoids a NAT gateway, which costs money every hour. In production you would put them in private subnets behind a NAT gateway or VPC endpoints. The Redis node does sit in **private subnets**.
- The Lambda function extracts **metadata and a report**, not image thumbnails, because thumbnails need an image library that is not part of the standard Lambda runtime.

## 2. Requirements

- An AWS account where you can create IAM roles, and region **us-east-1** (the same account you used for the earlier pipeline works).
- AWS CLI and SAM CLI installed, and `aws sts get-caller-identity` working.
- Windows PowerShell. Keep the project in a folder **outside OneDrive**, for example `C:\mediahub-aws`.
- Cost: the load balancer, two t3.micro servers and the Redis node bill by the hour, roughly a few cents per hour in total. Check the AWS pricing pages and delete everything after the demo (section 9).

## 3. Deploy step by step

1. **Unzip** the project to `C:\mediahub-aws`.
2. Open PowerShell and go to the folder:
   ```
   cd C:\mediahub-aws
   ```
3. **Check you are logged in:**
   ```
   aws sts get-caller-identity
   ```
   It must print your account ID.
4. **Build** the Lambda package:
   ```
   sam build
   ```
5. **Deploy.** Type this as a single line (the PDF wraps it only to fit the page) and replace the email with yours:
   ```
   sam deploy --stack-name mediahub --region us-east-1 --capabilities CAPABILITY_IAM CAPABILITY_NAMED_IAM --resolve-s3 --no-confirm-changeset --no-fail-on-empty-changeset --parameter-overrides AlertEmail=you@example.com
   ```
   It takes about 10 to 15 minutes, mostly for the load balancer and Redis. Do not press Ctrl+C. It ends with `Successfully created/updated stack - mediahub`.
6. **Confirm the email subscription.** Open your inbox (check spam) for "AWS Notification - Subscription Confirmation" and click **Confirm subscription**. Without this you get no upload emails.
7. **Get the website address:**
   ```
   $URL = aws cloudformation describe-stacks --stack-name mediahub --query "Stacks[0].Outputs[?OutputKey=='AppUrl'].OutputValue" --output text
   $URL
   ```
8. **Wait for the servers.** They install software on first boot, so the site may show 502 or 503 for 3 to 5 minutes after the stack finishes. Check: AWS Console, EC2, Target Groups, select the target group, **Targets** tab. Wait until both instances are **healthy**, then open the address in a browser.
9. **Smoke test.** Upload a small `.png` or `.txt` file. Its status should go from PENDING to COMPLETED within about 10 seconds (the page refreshes every 15 seconds, or press Refresh).

If your account cannot create ElastiCache, redeploy with `EnableCache=false` added after `AlertEmail=...` in the parameter list. The app then works without the cache, but you lose the caching demo.

## 4. What to prepare before the demo

- Open these browser tabs in us-east-1: the website, EC2 Instances, Target Groups, Auto Scaling Groups, S3, DynamoDB (Explore items), SQS, CloudWatch dashboard `MediaHub`, CloudFormation stack `mediahub`.
- Prepare four test files: a `.png` image, a `.txt` file, a `.pdf`, and a file named `bad.xyz` (any content, for the failure demo).
- Do a complete rehearsal the day before and take screenshots of every step as a backup.

## 5. Demo script (about 12 to 15 minutes)

| Step | What you do | What you say |
|---|---|---|
| 1 | Show the architecture diagram and the lab table in section 7 | The project uses every service from the lab plan, in one event-driven design |
| 2 | CloudFormation, stack `mediahub`, Resources tab | Everything was created from one template (infrastructure as code), so it is repeatable and deleted with one command |
| 3 | VPC console: subnets, route tables, security groups | Two AZs, public and private subnets. The internet reaches only the load balancer. Web servers accept traffic only from the load balancer. Redis accepts traffic only from web servers |
| 4 | Open the website. Point at the **Served by i-xxxx (AZ)** label, press Refresh several times | The load balancer spreads requests over servers in different AZs |
| 5 | Upload the `.png` | The browser asks the server for a presigned URL and uploads straight to S3, so the servers do not carry upload traffic |
| 6 | Show the item moving from PENDING to COMPLETED | S3 event to SNS to SQS to Lambda, then DynamoDB is updated |
| 7 | S3: uploads and processed buckets. DynamoDB: Explore items. Check your email | The event, the report JSON and the notification email |
| 8 | Upload `bad.xyz` | The processor rejects the type, marks it FAILED, and the message is retried 3 times, then moves to the dead-letter queue. Show the DLQ in SQS and the CloudWatch alarm |
| 9 | DynamoDB: Query using `status-index` with `FAILED` | A secondary index lets us query by status without scanning the table |
| 10 | Refresh the dashboard twice. Read the **Data source** line | First load reads DynamoDB. Loads within 30 seconds read Redis. Cache-aside pattern with a 30 second TTL |
| 11 | EC2, Volumes: show the 10 GiB volumes attached to the servers. Create a snapshot of one | EBS holds the logs and scratch files, and a snapshot is the backup |
| 12 | EC2, Instances, select one, Connect, Session Manager. Run `df -h` and `tail /data/logs/app.log` | The extra EBS volume is mounted at `/data` |
| 13 | In the same session run `aws s3 ls s3://UPLOADS_BUCKET_NAME` | It is denied. The server role may only read and write objects under `uploads/`, not list the bucket. This shows least privilege |
| 14 | IAM: show role `WebInstanceRole`, the Lambda role, and group `MediaHubReadOnlyAuditors` | Each component has only the permissions it needs |
| 15 | Run the load test (section 6) and show the ASG and CloudWatch dashboard | CPU rises, a CloudWatch alarm fires, the Auto Scaling Group adds servers up to 4, the load balancer starts using them |

Steps 8 and 15 take a few minutes of waiting. Start the load test earlier and talk about IAM and the architecture while it scales.

## 6. Load test for Auto Scaling

The web app has a `/stress` page that burns CPU for a number of seconds on the server that receives the request. In PowerShell (one line):

```
1..6 | ForEach-Object { Start-Process curl.exe -ArgumentList "-s","$URL/stress?s=300" -WindowStyle Hidden }
```

- Average CPU should climb above the 40 percent target within a minute or two.
- Auto Scaling adds instances after roughly 3 to 5 minutes. Watch EC2 Instances, or Auto Scaling Groups, Activity tab, or the `MediaHub` CloudWatch dashboard.
- Run the command again after 5 minutes if you need to keep the load on.
- Scale-in (removing servers) happens only after CPU stays low for roughly 15 minutes, so do not wait for it in the demo.
- If it does not scale, check that the burn requests reached servers (the page `/stress` returns JSON with the instance ID) and that the ASG maximum is 4.

## 7. How each lab maps to the project

| Lab | Where it appears | What to show |
|---|---|---|
| Lab 1, EC2 | Web servers launched from a launch template with a user data script | Instances list, Session Manager connection, user data |
| Lab 2, S3 | Uploads bucket (versioning, encryption, lifecycle, CORS, TLS-only bucket policy) and processed bucket | Bucket properties and policy, objects in both buckets |
| Lab 3, Lambda | `MediaHubProcessor` triggered by SQS | Function code, trigger, logs |
| Lab 3, EBS | 10 GiB volume per server mounted at `/data` | Volumes list, `df -h`, snapshot |
| Lab 4, SNS and SQS | Topic with an email and a queue subscription, processing queue, dead-letter queue | Subscriptions, queue attributes, DLQ message |
| Lab 5, IAM | Instance role, Lambda role, read-only auditors group | Role policies and the denied `s3 ls` |
| Lab 5, VPC | Custom VPC, 2 public and 2 private subnets, route tables, internet gateway, 3 chained security groups | VPC resource map and security group rules |
| Lab 6, DynamoDB | `MediaHubTable` with a `status-index` secondary index | Explore items and the FAILED query |
| Lab 7, ElastiCache | Redis cache-aside for the dashboard | The Data source line on the page |
| Lab 8, Scaling | Application Load Balancer, target group health checks, Auto Scaling Group with target tracking at 40 percent CPU | Load test and scaling activity |

## 8. Viva questions and answers

- **Why does the browser upload directly to S3?** Presigned URLs keep large uploads off the servers, so they stay small and cheap, and S3 scales on its own.
- **Why SNS, then SQS, then Lambda?** SNS fans out one event to several subscribers (email and queue). SQS buffers bursts and retries failures. Lambda processes at its own pace.
- **What is the dead-letter queue for?** A message that fails 3 times is moved aside so it cannot block or loop forever, and an alarm tells the operator.
- **Why DynamoDB?** It is a managed key-value store that scales and needs no servers. The partition key is `media_id`, and the `status-index` supports queries by status.
- **What is cache-aside?** The app checks Redis first. On a miss it reads DynamoDB and stores the result in Redis with a short TTL. The cache can be up to 30 seconds stale for status changes made by Lambda. Uploading a file clears it immediately.
- **Why are health checks needed?** The load balancer calls `/health` and stops sending traffic to a broken server. The Auto Scaling Group also replaces unhealthy servers.
- **How does Auto Scaling decide?** A target tracking policy keeps average CPU near 40 percent. CloudWatch alarms drive scale-out and scale-in, between 2 and 4 instances.
- **How is it highly available?** The load balancer and servers span two AZs, and a failed instance is replaced automatically. DynamoDB, S3 and SQS are multi-AZ managed services. The Redis node is a single node, which is a limitation.
- **How is it secure?** Buckets are private and encrypted, the bucket policy forces TLS, security groups chain from the internet to the load balancer to the servers to Redis, and IAM roles are least privilege. The servers have no stored access keys.
- **What would you improve?** Put the servers in private subnets with a NAT gateway or VPC endpoints, add HTTPS with a certificate, add user login, use a Redis replication group for high availability, and generate thumbnails with a Lambda layer.
- **What are the limitations?** Single region, one Redis node, HTTP only, no authentication, metadata extraction instead of thumbnails.

## 9. Cleanup (do this after the evaluation)

1. **Empty both buckets** (they are versioned, so use the console): S3, select the bucket named `mediahub-uploads-...`, click **Empty**, confirm. Repeat for `mediahub-processed-...`.
2. **Delete the stack:**
   ```
   sam delete --stack-name mediahub --region us-east-1 --no-prompts
   ```
   or CloudFormation, select `mediahub`, Delete. It takes several minutes.
3. Delete any EBS snapshot you created by hand (EC2, Snapshots), because the stack does not own it.
4. Optionally delete the earlier pipeline stack the same way (`media-pipeline`, after emptying its bucket).
5. Deactivate and delete the IAM access key you created for the CLI.

## 10. Troubleshooting

| Problem | What to check |
|---|---|
| Stack fails with ROLLBACK | CloudFormation, stack, Events tab, find the first red CREATE_FAILED line and read its reason. Delete the failed stack, fix, redeploy. Paste the reason to get help |
| Error mentions a subscription or "not authorized" for a service | The account is not fully activated or restricts that service. Fix billing, or ask for a college lab account. If it is ElastiCache, redeploy with `EnableCache=false` |
| Website shows 502 or 503 | Servers are still starting (wait 5 minutes) or unhealthy. Check Target Groups, Targets. Connect with Session Manager and read `/var/log/mediahub-bootstrap.log` and `/data/logs/app.log` |
| Upload says failed (403) | The presigned URL expired (15 minutes), or the browser blocked the request. Refresh the page and try again |
| Status stays PENDING | Lambda not triggered. Check the SNS subscription to the queue, the queue for messages, and the Lambda logs in CloudWatch |
| Dashboard always says DynamoDB | `EnableCache` is false, Redis is not ready yet, or the cache expired (30 seconds). Refresh twice quickly |
| No email | Confirm the subscription, check spam |
| Auto Scaling does not add servers | Wait 5 minutes, check the stress requests returned JSON, and check the CPU in the dashboard |
| `sam build` fails with access denied | The project is inside OneDrive. Move it to `C:\mediahub-aws` |
