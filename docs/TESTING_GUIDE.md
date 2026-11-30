# MediaHub: Testing and Screenshot Guide

Follow this once, in order, after the stack `mediahub` is deployed. It tells you where to click, what you should see, and exactly when to take each screenshot. Total time: about 2 hours, most of it waiting.

## 0. Before you start

**What you need:** the stack in status CREATE_COMPLETE, both servers healthy, and the site open in a browser.

**Prepare your screenshot folder** (PowerShell):
```
New-Item -ItemType Directory -Force C:\mediahub-shots | Out-Null
```
- Press **Win + Shift + S** to capture a region. Paste it into Paint or save it as `S01_stack-complete.png` in that folder. Use the screenshot IDs in section 13 as file names, so they sort in order.
- Keep the browser address bar and the **region (N. Virginia)** visible in console shots. It proves where you ran things.
- Never capture an access key, secret key or password. Account IDs and your email are fine for coursework.
- For long waits, record the screen with **Win + Alt + R** (Xbox Game Bar) as a video backup.

**Set the site address in PowerShell** (you need it several times):
```
$URL = aws cloudformation describe-stacks --stack-name mediahub --query "Stacks[0].Outputs[?OutputKey=='AppUrl'].OutputValue" --output text
$URL
```

**Create the test files** (the PNG you already have works as the image):
```
New-Item -ItemType Directory -Force C:\test | Out-Null
Set-Content C:\test\notes.txt -Value "Hello MediaHub. This is a test note.","It has two lines." -Encoding ascii
Set-Content C:\test\bad.xyz -Value "this file type is not supported" -Encoding ascii
```
Also keep any small `.pdf` file in `C:\test`.

## 1. Suggested order (saves waiting time)

| Time | Do this | Why this order |
|---|---|---|
| 0:00 | Test 1 (stack), Test 2 (network) | Quick, no waiting |
| 0:15 | Test 3 (load balancing) | Needs the site only |
| 0:25 | **Test 6 step 1: upload `bad.xyz` now** | The dead-letter queue needs 2 to 3 minutes, so start the clock early |
| 0:30 | Test 4 (upload flow) and Test 5 (text and PDF) | Meanwhile the failure path finishes |
| 0:50 | Test 6 (rest of the failure path), Test 7 (cache) | By now the DLQ and alarm have the data |
| 1:10 | **Start Test 10 load test** | Scaling needs 5 to 10 minutes |
| 1:12 | Test 8 (EBS and Session Manager), Test 9 (IAM) while it scales | Use the waiting time |
| 1:40 | Finish Test 10 screenshots, then Test 11 (configuration shots) | Scaling is done by now |
| 2:00 | Reset scaling, then decide whether to delete the stack (section 14) | Stop the billing |

## 2. Test 1: The stack and its resources

**Where:** AWS Console, CloudFormation, Stacks, `mediahub`.
1. Open the **Overview** tab. **Screenshot S01:** status CREATE_COMPLETE.
2. Open **Resources**. Scroll so many resource types are visible (VPC, ALB, ASG, Lambda, DynamoDB, SQS, SNS, ElastiCache). **Screenshot S02.**
3. Open **Outputs**. **Screenshot S03:** shows `AppUrl` and the bucket and queue names.

**Say:** "Everything was created from one template, so it is repeatable and can be removed with one command."

## 3. Test 2: Network and security (VPC lab)

**Where:** VPC console, us-east-1.
1. **Your VPCs**, select `MediaHub-VPC`, open the **Resource map** tab. It shows 4 subnets across 2 AZs and the route tables. **Screenshot S04.**
2. **Route tables**: open `MediaHub-Public-RT`, Routes tab, showing `0.0.0.0/0` to an internet gateway. **Screenshot S05.** Then open `MediaHub-Private-RT`, which has only the local route. **Screenshot S06.**
3. **Security groups**: open the three groups tagged `MediaHub-ALB-SG`, `MediaHub-Web-SG` and `MediaHub-Cache-SG`, Inbound rules tab. **Screenshot S07** (show all three, or take one each). The web group allows port 80 only from the ALB group. The cache group allows 6379 only from the web group.

**Say:** "The internet can reach only the load balancer. The servers accept traffic only from the load balancer, and Redis accepts traffic only from the servers."

## 4. Test 3: Load balancing and health checks

**Where:** EC2 console, Target Groups (left menu, under Load Balancing).
1. Select the target group whose name starts with `mediah`. Open the **Targets** tab. Both instances must show **healthy**, in different Availability Zones. **Screenshot S08.**
2. Open the website in the browser. **Screenshot S09:** the page with the "Served by i-... (us-east-1a)" label.
3. In PowerShell, request the site 12 times and print which server answered:
   ```
   1..12 | ForEach-Object { (Invoke-RestMethod "$URL/api/media").instance }
   ```
   You should see at least two different instance IDs. **Screenshot S10** of the output.
4. Press Refresh in a private browser window a few times, and take a second site screenshot that shows a different instance ID. **Screenshot S11.**

**If you only ever see one instance:** one server may be unhealthy. Re-check S08 and wait a few minutes.

**Say:** "The load balancer health-checks `/health` and sends traffic only to healthy servers in both AZs."

## 5. Test 4: The upload flow (S3, SNS, SQS, Lambda, DynamoDB)

**Where:** the website, then S3, Lambda, DynamoDB consoles.
1. On the website choose `img_test_circuit_1.png` (or any PNG or JPG) and click **Upload**. **Screenshot S12:** the "Uploaded" message. If you see PENDING in the table before it changes, capture that too. It usually changes within seconds.
2. After about 15 seconds press Refresh. **Screenshot S13:** the row shows COMPLETED and the Details column shows width and height.
3. **S3**, bucket `mediahub-uploads-...`, folder `uploads/`, then the folder named with the ID. **Screenshot S14:** the uploaded object.
4. **S3**, bucket `mediahub-processed-...`, folder `processed/`. Open the `.json` file with **Open** (or download it). **Screenshot S15:** the report content.
5. **DynamoDB**, Tables, `MediaHubTable`, **Explore table items**. **Screenshot S16:** the item with status COMPLETED.
6. **Lambda**, function `MediaHubProcessor`. On the overview page, **Screenshot S17** showing the SQS trigger. Then open **Monitor**, **View CloudWatch logs**, and the latest log stream. **Screenshot S18** showing the "COMPLETED" log line.
7. **Email.** Open the SNS notification email for this upload. **Screenshot S19:** the raw S3 event (`ObjectCreated:Put`, bucket and key).

**Say:** "The browser uploaded straight to S3 with a presigned URL. S3 sent an event to SNS, which fanned out to my email and an SQS queue. Lambda read the queue, wrote a report, and updated DynamoDB."

## 6. Test 5: Other file types

1. Upload `C:\test\notes.txt`. After a few seconds it should show COMPLETED with `lines` and `words` in Details. **Screenshot S20.**
2. Upload any `.pdf`. Details should show `pages_estimate`. Include it in S20 (one screenshot of the table with all rows is fine).

## 7. Test 6: The failure path (SQS dead-letter queue and CloudWatch alarm)

**Start this early (see the order table).**
1. On the website upload `C:\test\bad.xyz`. **Screenshot S21:** the row with status FAILED and the error "Unsupported file type". It appears within seconds of the first attempt.
2. Select **FAILED** in the Filter drop-down. **Screenshot S22** (this uses the DynamoDB secondary index).
3. **Wait 3 minutes.** The message is retried every 60 seconds, 3 times in total, then moves to the dead-letter queue.
4. **SQS**, queue `MediaHubProcessingDLQ`. The page shows "Messages available: 1". It can take a minute to update, so refresh. **Screenshot S23.** Optionally click **Send and receive messages**, **Poll for messages**, open the message, and capture the body (S24).
5. **Lambda**, `MediaHubProcessor`, **Monitor**, logs. **Screenshot S25:** the "FAILED" log lines, repeated three times.
6. **CloudWatch**, **Alarms**. The alarm `MediaHub-DLQ-has-messages` should be **In alarm** after a few minutes. **Screenshot S26.**
7. **DynamoDB**, `MediaHubTable`, **Explore table items**. Switch from **Scan** to **Query**, choose the index `status-index`, enter `FAILED`, and Run. **Screenshot S27:** only the failed item.

**Say:** "A message that fails three times is moved aside so it cannot loop forever, and an alarm tells the operator. The status index lets me query failures without scanning the whole table."

## 8. Test 7: Caching with ElastiCache

1. Wait 30 seconds without touching the site (the cache lifetime is 30 seconds).
2. In PowerShell run it three times in a row:
   ```
   1..3 | ForEach-Object { $r = Invoke-RestMethod "$URL/api/media"; "$($r.source)  $($r.ms) ms  $($r.instance)" }
   ```
   The first line should say DynamoDB and the next ones ElastiCache (Redis). **Screenshot S28** of this output.
3. On the website press Refresh twice within a few seconds. **Screenshot S29:** the "Data source" line reading ElastiCache (Redis).
4. **ElastiCache** console, **Redis OSS caches** (or Valkey/Redis caches), select the cluster. **Screenshot S30:** the cluster details and its subnet group showing the private subnets.

**Notes:**
- Uploading a file clears the cache, so the first read after an upload comes from DynamoDB.
- A status change made by Lambda can appear up to 30 seconds late, because the cache is not told about it.
- Do not claim a big speed-up. With this little data both reads take a few milliseconds. The benefit is fewer database reads.
- If it always says DynamoDB, the cache may be disabled or still starting. Read `/data/logs/app.log` (Test 8).

## 9. Test 8: EBS volumes and Session Manager (EC2 and EBS labs)

**Where:** EC2 console.
1. **Volumes** (left menu). Each server has a root volume and a 10 GiB volume. **Screenshot S31.**
2. **Instances**, select one `MediaHub-Web` instance, click **Connect**, tab **Session Manager**, **Connect**. If Connect is greyed out, wait a few minutes after boot.
3. In the terminal that opens run:
   ```
   df -h /data
   lsblk
   tail -n 5 /data/logs/app.log
   sudo systemctl status mediahub --no-pager
   ```
   **Screenshot S32:** `/data` mounted on the second disk and the service active (running).
4. Back in the console: **Volumes**, select the 10 GiB volume, **Actions**, **Create snapshot**, add the description "MediaHub demo snapshot", and Create. Open **Snapshots**. **Screenshot S33:** the snapshot (it may still show pending, which is fine).

**Remember to delete this snapshot at cleanup.** The stack does not own it.

**Say:** "Each server has a second EBS volume for logs and scratch files, mounted at /data. A snapshot is the backup."

## 10. Test 9: IAM and least privilege

1. In the same Session Manager terminal run:
   ```
   aws s3 ls s3://mediahub-uploads-<ACCOUNT_ID>-us-east-1
   aws dynamodb list-tables --region us-east-1
   ```
   Both should return **AccessDenied**. The server role may only read and write objects under `uploads/` and use one table, not list the bucket or other tables. **Screenshot S34.**
2. **IAM**, **Roles**. Open the role whose name starts with `mediahub-WebInstanceRole`. **Screenshot S35:** the Permissions tab showing the policy.
3. Open the role starting with `mediahub-ProcessorFunctionRole`. **Screenshot S36:** the Lambda role permissions.
4. **IAM**, **User groups**, `MediaHubReadOnlyAuditors`. **Screenshot S37:** the group's read-only policy.

**Say:** "Every component has only the permissions it needs. The servers use a role, so there are no stored access keys."

## 11. Test 10: Auto Scaling load test

**Where:** EC2, Auto Scaling Groups, `MediaHub-ASG`; CloudWatch, Dashboards, `MediaHub`.

**Before:**
1. **Screenshot S38:** the ASG **Overview** showing desired capacity 2, min 2, max 4, and the Activity tab with no new activity.
2. **Screenshot S39:** the CloudWatch dashboard `MediaHub` before the test (CPU low).

**Start the load** (one line, PowerShell):
```
1..6 | ForEach-Object { Start-Process curl.exe -ArgumentList "-s","$URL/stress?s=300" -WindowStyle Hidden }
```
**Now watch and capture:**
| About when | What to capture | ID |
|---|---|---|
| +2 to 3 minutes | CloudWatch dashboard: the CPU line climbing above 40 | S40 |
| +4 to 6 minutes | CloudWatch, Alarms: the alarm named `TargetTracking-MediaHub-ASG-AlarmHigh-...` In alarm | S41 |
| +5 to 8 minutes | ASG, **Activity** tab: "Launching a new EC2 instance" entries | S42 |
| +8 to 12 minutes | EC2 Instances list with 3 or 4 `MediaHub-Web` instances running | S43 |
| +10 to 15 minutes | Target Group, Targets tab: the new instances going from initial to healthy | S44 |

If CPU does not rise, check that the 6 requests returned JSON, or run the line again. If the ASG does not scale, wait up to 5 minutes. Scale-out always lags.

**After the test:**
- The burn ends by itself after 300 seconds. Scale-in takes about 15 minutes of low CPU. You do not have to wait for it.
- To save money, return capacity to 2 immediately:
  ```
  aws autoscaling set-desired-capacity --auto-scaling-group-name MediaHub-ASG --desired-capacity 2
  ```
- The servers can burst above their baseline CPU, which may add a very small extra charge. Keep the test short.

**Say:** "A target tracking policy keeps average CPU near 40 percent. When it rose, CloudWatch alarmed, the Auto Scaling Group launched more servers, and the load balancer sent traffic to them once they were healthy."

## 12. Test 11: Configuration screenshots (take them last, they need no waiting)

| ID | Where | What it must show |
|---|---|---|
| S45 | S3, uploads bucket, Properties | Versioning enabled and default encryption on |
| S46 | S3, uploads bucket, Permissions | Block public access on, the bucket policy (TLS only), the CORS rules |
| S47 | S3, uploads bucket, Management | The two lifecycle rules |
| S48 | S3, uploads bucket, Properties, Event notifications | The SNS destination for `uploads/` |
| S49 | SNS, topic `MediaHubUploads`, Subscriptions | The email subscription **Confirmed** and the SQS subscription |
| S50 | SQS, `MediaHubProcessingQueue`, Dead-letter queue tab | Redrive to `MediaHubProcessingDLQ`, max receives 3 |
| S51 | DynamoDB, `MediaHubTable`, Indexes | The `status-index` secondary index |
| S52 | EC2, Launch Templates, `MediaHubWeb`, Details | The instance type, IAM instance profile and the extra volume |
| S53 | EC2, Load Balancers, `MediaHub-ALB` | The listener on port 80 and the two AZs |

## 13. Screenshot checklist

| ID | Test | Content |
|---|---|---|
| S01 to S03 | 1 | Stack complete, resources, outputs |
| S04 to S07 | 2 | VPC map, public and private routes, security groups |
| S08 to S11 | 3 | Healthy targets, site, instance IDs from the loop, second instance |
| S12 to S19 | 4 | Upload, COMPLETED, S3 objects, report JSON, DynamoDB item, Lambda trigger, logs, email |
| S20 | 5 | Text and PDF results |
| S21 to S27 | 6 | FAILED row, filter, DLQ message, failed logs, alarm, status query |
| S28 to S30 | 7 | Cache output, site data source, cluster |
| S31 to S33 | 8 | Volumes, `df -h`, snapshot |
| S34 to S37 | 9 | Access denied, role permissions, group |
| S38 to S44 | 10 | Scaling before, CPU, alarm, activity, instances, healthy targets |
| S45 to S53 | 11 | Configuration |

Put them in a Word or PowerPoint file with a one-line caption under each, in this order. That is your report.

## 14. After the tests: stop the charges

1. Run the capacity reset from Test 10 if you scaled up.
2. Decide: if the evaluation is within a few hours, keep the stack. Otherwise delete it and redeploy shortly before (10 to 15 minutes, plus 5 minutes for the servers). To delete:
   1. S3, select each `mediahub-` bucket, **Empty**, confirm.
   2. `sam delete --stack-name mediahub --region us-east-1 --no-prompts`
   3. EC2, Snapshots, delete the snapshot you made.
3. Check Billing, Bills and Cost Explorer the next day. Set a monthly budget alert of about $5.
4. After the evaluation, delete your IAM access key (IAM, Users, Security credentials).

## 15. Troubleshooting during the tests

| Problem | Fix |
|---|---|
| Site shows 502 or 503 | Servers still starting, wait 5 minutes. Check Target Group Targets |
| Always the same instance ID in the loop | One server unhealthy, check S08 |
| Upload fails with 403 | Presigned link expired (15 minutes). Reload the page and retry |
| Status stays PENDING | Check Lambda logs and the SQS queue for stuck messages |
| DLQ shows 0 messages | Wait 3 to 4 more minutes and refresh. Check Lambda logs for the three FAILED lines |
| Cache never used | Wait 30 seconds, then run the three-call loop. Check `/data/logs/app.log` |
| Session Manager unavailable | Wait a few minutes after boot. Check the instance is running and has a public IP |
| `aws s3 ls` unexpectedly works | You ran it on your own computer, not in the server terminal |
| Scaling does not start | Re-run the stress command and wait. Check the ASG maximum is 4 |
