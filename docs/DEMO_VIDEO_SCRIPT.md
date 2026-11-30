# MediaHub: Demo Video Script (about 8 minutes)

A shot list with narration for the demo video. Record each part separately, then trim waiting time when you edit.

## Before recording

- Stack deployed, both servers healthy, SNS email confirmed, the `MediaHub` CloudWatch dashboard working.
- Browser at 100% zoom, only the tabs you need open, notifications turned off, region **N. Virginia** visible.
- Test files ready in `C:\test`: a PNG, `notes.txt`, and `bad.xyz`.
- Record at 1920x1080. On Windows use **Win + Alt + R** (Xbox Game Bar) or OBS Studio, with your microphone on. Do a 20-second test recording first and check the audio.
- Never show an access key, secret key or password.

## Shot list

| Time | Screen | Narration (say in your own words) |
|---|---|---|
| 0:00 | Title slide | "This is MediaHub, a scalable media upload and processing platform built on AWS for my cloud computing lab." |
| 0:30 | Architecture diagram (`docs/MediaHub_Architecture.png`) | "Users reach an Application Load Balancer. Servers in two Availability Zones run the web app in an Auto Scaling Group. Uploads go straight to S3, which triggers SNS, SQS and Lambda, and results are stored in DynamoDB. Redis caches dashboard reads." |
| 1:30 | CloudFormation: stack `mediahub`, Resources tab | "Everything was created from one template, so it is repeatable." |
| 2:00 | VPC resource map and the three security groups | "Two Availability Zones, public and private subnets. The internet reaches only the load balancer. Servers accept traffic only from it, and Redis only from the servers." |
| 2:45 | Website, then the PowerShell instance ID loop | "The page shows which server answered. Requests are spread across two servers in different zones." |
| 3:30 | Upload the PNG, wait for COMPLETED | "The browser got a presigned URL and uploaded directly to S3. Within seconds the status changes from PENDING to COMPLETED, with the image size." |
| 4:15 | S3 buckets, DynamoDB item, Lambda logs, email | "S3 sent an event to SNS, which emailed me and queued the message. Lambda processed it, wrote a report to the processed bucket and updated DynamoDB." |
| 5:00 | Upload `bad.xyz`, then SQS dead-letter queue and CloudWatch alarm | "An unsupported file is marked FAILED, retried three times, then moved to the dead-letter queue, and an alarm fires." |
| 5:50 | Refresh the dashboard twice | "The first read comes from DynamoDB, the next from Redis." |
| 6:15 | EC2 Volumes, Session Manager: `df -h`, denied `aws s3 ls` | "Each server has an extra EBS volume mounted at /data. The server's role cannot list the bucket, which shows least privilege." |
| 7:00 | Load test, ASG Activity tab, CloudWatch dashboard (sped up) | "I generated CPU load. When average CPU passed the 40 percent target, the Auto Scaling Group launched more servers." |
| 7:45 | Closing slide | "Uploads bypass the servers, processing is decoupled with retries, reads are cached, and the system scales with load. Thank you." |

## Editing tips

- Start the load test before recording that section, record the waiting, then **speed it up 8x to 10x** or cut to the result.
- Trim every wait over 5 seconds, and keep the final video between 6 and 9 minutes.
- Add short captions for each section title if your editor allows (Clipchamp, which ships with Windows, works well).
- Export as MP4, 1080p.

## Sharing

Upload to YouTube as **Unlisted** or to Google Drive with link access, and paste the link in your submission and in the repository README. Keep a local copy as a backup.
