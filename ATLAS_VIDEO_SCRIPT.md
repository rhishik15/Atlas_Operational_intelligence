# Atlas Operations Intelligence Assistant

**10-minute screen share · Northstar Systems · Rhishik**

*Use the italic lines as screen cues. The plain paragraphs are your spoken lines. Each time slot includes the clicks and pauses. Rehearse once with the actual model and inbox. Keep the questions ready to paste.*

## Part 1 — Introduction and Project Context

*00:00–01:00 · Start on [Atlas](http://127.0.0.1:7860/). Keep the title in view, then point to the three tabs.*

Good morning, everyone. I'm Rhishik, and I chose the Operations Intelligence project.

At Northstar Systems, a manager asks, “People keep getting locked out. Who handles that, and how often has it happened?”

The coordinator needs the procedure. The team lead needs a count. And before the meeting ends, the manager wants a summary to share.

With Atlas, I can look up the rule, count the cases and email a report before that meeting ends.

## Part 2 — Problem Understanding, Dataset Overview and Architecture

*01:00–01:30 · Show [operations_issues.csv](extracted_docs/sample_data/operations_issues.csv). Point to the header and OPS-1004, then switch to [operations_sop.pdf](extracted%20folder/operations_sop.pdf).*

Each row is one issue. We have 84, reported between August 2 and October 31, 2026.

Each ID comes with a timestamp, region, team, category, description, priority, status and resolution time.

This service delay is still in progress. Remember that blank time.

*01:30–02:00 · Return to tab 1. Point to “Ask a Question” and “Routed Processing Component.”*

Gradio takes the question. My Python router checks for procedure keywords first. Those questions go to document search. For counts and averages, pandas works directly on the records.

Atlas also turns the validated records into an HTML report that n8n emails.

## Part 3 — RAG Implementation and Document Question Answering

*02:00–02:35 · Upload operations_sop.pdf. Click “Process SOP & Build Vector Store.” Show the status while explaining.*

Atlas extracts text from PDF pages or reads a plain text file. It splits the text into chunks of up to 800 characters. A little overlap, up to 150 characters, helps keep a rule together across a break.

MiniLM turns each chunk into numbers called embeddings. FAISS indexes them so we can search by meaning, even when my wording differs from the document.

*02:35–03:00 · Ask “According to the SOP, who is responsible for Access & Login issues?” Click “Ask Atlas Assistant.” Compare the answer and supporting excerpts with section 2 of the PDF.*

FAISS retrieves up to four passages. LangChain puts them into a prompt and asks DeepSeek to answer using only that evidence. That's retrieval-augmented generation, or RAG.

Here's the ownership row. It says IT Support. That's my first check.

*03:00–03:25 · Ask “How should a Critical issue be escalated?” Show the answer beside the Critical row in section 3.*

Notify the Operations Lead immediately, involve the owning team and reassess until things stabilize.

The one-hour target is for the first response. Promising a fix within an hour would change the rule.

*03:25–03:40 · Ask “What is the 24/7 support phone number in the SOP?” Show the response and section 8.*

Section eight gives no number. Atlas should say it can't verify one.

## Part 4 — Structured Data Analysis and Core Business Logic

*03:40–04:10 · Upload operations_issues.csv and click “Upload & Validate Issues Data.” Show the assessment, validation notes and preview.*

Pandas loads CSV or Excel files. I check nine required columns, drop missing IDs and keep each ID's first occurrence.

I parse dates, check status and priority labels, and convert durations to numbers. Invalid dates get flagged. Negative or unreadable times stay out of the average.

*04:10–04:35 · Ask “How many issues are unresolved?” Show the pandas route. Open tab 2 and click “Calculate Core Issue Metrics.”*

Five are open and seven are in progress. That's twelve outstanding. Sixty are resolved and twelve are closed, giving us 72 completed.

The four status counts match all 84 unique IDs in the CSV.

*04:35–05:00 · Click “Run Workload & Performance Analysis.” Show the category, team and monthly tables.*

Here's the other half of our opening question. Access and Login was the most common category, with 24 cases. IT Support handled 34, including ten equipment issues.

By month, August had 25, September peaked at 30 and October had 29.

*05:00–05:20 · Return to tab 1. Ask “What was the average resolution time?” Point to the calculation basis.*

Remember the blank? I excluded unfinished work. The valid times for 72 completed cases total 1,600.5 hours. Dividing by 72 gives 22.23 hours. Counting blanks as zero would bring it down to 19.05.

## Part 5 — HTML Report Generation and Business Insights

*05:20–05:55 · Show the last answer, then open tab 3. Click “Generate Atlas Operations Performance Report.” Pause on the title, dates and summary cards.*

I just asked about one average. Here's the full Atlas Operations Performance Report.

The button recalculates the metrics from the validated records. The earliest and latest valid dates set the reporting period. Python fills the same HTML template each time, whatever the last question was.

Here are the same totals, statuses, leading category, busiest team and resolution average.

*05:55–06:40 · Scroll through “What stood out,” “Monthly overview” and “Across regions.” Pause on 28.6% and North's count.*

For the meeting, I'd start with the five open cases. Who can pick those up today?

Next, access and login accounts for 28.6 percent of all issues. I'd review those descriptions together to see whether the same sign-in problem keeps coming back.

North reported 28 cases, a third of the total. I'd want the number of users in each region before comparing incident rates.

The summary comes first. Simple HTML tables and inline styling let people check the detail right in their email.

## Part 6 — n8n Webhook Integration and Email Automation

*06:40–07:10 · Open the [n8n workflow](http://localhost:5678/workflow/AtlasMail7pQ4x9Z). Show all five nodes. Open “Receive Atlas report,” then “Valid report request?”*

With n8n, I can trace each step of delivery.

Gradio triggers a Python HTTP POST to the webhook. The JSON carries the recipient, report title and HTML report.

The IF node checks for a single email address, a nonblank subject on one line and a report with content.

*07:10–07:30 · Run the [prepared invalid request](#part-6-demo). Show HTTP 400 and follow the false output to “Return validation error.”*

I sent an incomplete address directly to n8n. It took the false branch and returned 400 before reaching SMTP. That's useful because this request bypassed the form.

*07:30–07:55 · Return to tab 3. Enter your authorized test inbox and click “Send Email” once. Show “Report & Email Feedback,” then the successful n8n execution and its true path.*

On the true branch, Send Email fills in the address, subject and HTML body.

After the mail server accepts it, Confirm submission sends a response back. Gradio displays that result here.

*07:55–08:20 · Open the matching inbox message. Show its subject, dates, summary and tables. Use the next lines only after verifying receipt.*

Here's the email. I can see the same August-to-October dates, 84 issues and twelve pending. The tables have come through too.

That confirms delivery as well as submission.

## Part 7 — Testing, Debugging, Error Handling and Security

*08:20–08:45 · In tab 3, replace the address with `test@`. Click “Send Email.” Pause on the full error message.*

This time the form says, “Error: 'test@' is not a valid email address. Email delivery was prevented.”

Python caught it before n8n ran. An empty report also stops here.

For accuracy, I compared the answers with the SOP and checked the status totals and average against the CSV.

*08:45–09:20 · Show the connection and timeout handlers in `send_report_email`, then `.gitignore` and the variable names in `.env.example`. Keep credentials hidden.*

Sending initially failed because nothing was listening on port 5678. I started n8n in Docker, published the workflow and verified the webhook.

I keep the model key and webhook URL in local settings, exclude the environment file from Git and store the mail password in n8n. I also keep tokens and private addresses out of screenshots.

## Part 8 — Code Walkthrough, GitHub Submission and Final Learnings

*09:20–09:40 · Show the GitHub file tree and sample data. Point to the Gradio bindings in app.py, then `retrieve_relevant_passages`, `calculate_core_issue_metrics`, `generate_operations_report` and `send_report_email` in backend.py.*

App.py connects the buttons to these backend functions for search, calculations, reports and email.

Install the requirements, configure the model and webhook, start n8n and run python app.py.

*09:40–10:00 · Show the README setup steps, screenshots of Atlas, n8n, the email and the error, then the accessible recording link. Pause on the project title.*

My biggest lesson came from that blank cell. One assumption changed the average by over three hours.

The webhook checks the input, but it can't identify the caller yet. I'd add authentication before sharing it more widely.

Thank you.

---

**10:00 · Stop recording.** The remaining material is for practice.

## Rehearsal checks

- Set a readable zoom level, mute notifications and check your microphone. Keep the PDF sections, code functions and inbox ready in separate tabs.
- Practice the three SOP questions. If a response is slow, trim the waiting time in the recording. Verify the answer against the passage before presenting it as correct.
- Check whether n8n retains successful executions. If it doesn't, capture the successful run in the editor during rehearsal and label it as a rehearsal run. If delivery is pending, say “I can confirm submission. I'll check the inbox before claiming delivery.” Record the inbox comparison when the message arrives.
- Verify the GitHub page, screenshots and README before showing them. After uploading the video, check the link while signed out. Record the final README shot separately if needed.

### Part 6 demo

*Keep the address exactly as shown. Run this in Terminal while the local workflow is published. This bypasses the Gradio form so the viewer can see the webhook's own validation.*

```bash
curl -sS -w '\nHTTP %{http_code}\n' \
  -H 'Content-Type: application/json' \
  -d '{"recipient":"test@","report_title":"Validation check","html_report":"<p>Test</p>"}' \
  http://127.0.0.1:5678/webhook/atlas-operations-report
```

**Expected result** — HTTP 400 with a JSON error describing the required fields. The true branch leads to SMTP and then **Confirm submission**. Only demonstrate a real delivery with an authorized test inbox.

### Recording checklist

Use these to prepare evidence. Mark a test complete only after observing the result. Keep the original samples intact.

| Check | What to look for |
|---|---|
| Missing upload, empty file or missing required column | A prompt to upload or a validation failure that identifies the problem |
| Duplicate ID, invalid date or negative duration in a separate test fixture | Duplicate removed, date flagged, duration excluded from the mean |
| SOP ownership, escalation and unsupported number | Compare the answer and the retrieved evidence with sections 2, 3 and 8 |
| Counts and timing | 5 + 7 + 60 + 12 = 84. 1,600.5 ÷ 72 = 22.23 hours |
| Report after a narrow question | Complete period, all status counts, category, team, average and both breakdowns |
| Send before generating a report in a fresh session | Empty-report warning before any request |
| Invalid recipient after generating a report | Address error, no email sent |
| Webhook unavailable or SMTP failure | Connection or workflow error. Confirm the last completed step before retrying |
| Valid send to your test inbox | Compare Gradio feedback, available execution evidence and the received HTML |
| Direct invalid webhook request | The Part 6 command returns HTTP 400 through **Return validation error** |

## Follow-up interview · 20 questions and answers

### 1. What business problem does Atlas solve, and who uses it?

Operations staff need to check policy, count work and share a summary during the same review. A coordinator can check ownership, a lead can see the backlog and a manager can receive the report. Everyone can trace the answer back to the same two sources.

### 2. Which files did you use, and why?

`operations_issues.csv` holds 84 individual records. It tells me what happened and when. `operations_sop.pdf` tells me how Northstar expects staff to respond. For example, the CSV shows who handled a particular case, while the SOP names the team that should own that category.

### 3. Can you walk me through the complete architecture?

Gradio holds the validated DataFrame, FAISS index and generated HTML in session state. Python routes questions to pandas or document search. For document questions, LangChain supplies retrieved text to DeepSeek and returns the answer alongside the excerpts. A separate button recalculates the report from the DataFrame. The send action posts it to n8n. The IF node either rejects the request with HTTP 400 or passes it to SMTP and returns confirmation after submission.

### 4. How does the application choose between the document and the data?

`classify_question_route` lowercases and trims the question. It checks procedure terms first, then data keywords, and defaults to SOP search. “Who is responsible for Data Quality?” goes to the SOP. “Which team received the most issues?” goes to pandas. A mixed question can hit the first matching rule, so I'd split it into two.

### 5. What is RAG, and why use it here?

Retrieval-augmented generation means looking up relevant material before asking the model to answer. Northstar has its own escalation rules. Giving the model those passages lets it use the company's wording, and showing the evidence lets the user challenge a wrong interpretation.

### 6. Why divide the document into chunks? What if the size is wrong?

A tiny chunk might contain “within one hour” without saying which priority it belongs to. A huge chunk might mix every priority and several unrelated rules. I chose 800 characters with up to 150 characters of overlap as a starting point. I'd tune it by checking whether known questions retrieve their full rules.

### 7. What are embeddings, and why FAISS?

Embeddings are numerical representations of text that let me compare meaning. I use `sentence-transformers/all-MiniLM-L6-v2` locally for the passages and queries. FAISS searches those vectors and returns up to four nearby passages. For this SOP, a local index is simple to run and inspect.

### 8. What do LangChain and DeepSeek each do?

LangChain provides the document loaders, splitter, retrieval integration, prompt template and output parser. DeepSeek receives the question and selected text and writes the answer. I can inspect the passages even if the model service fails.

### 9. What happens when the document doesn't contain the answer?

If retrieval returns nothing, the handler gives the verification fallback directly. If it returns related text without the answer, the prompt asks the model to say it can't verify the information. That's why I test the phone-number question. A similar passage alone doesn't prove a claim.

### 10. How do you validate the structured data?

I reject empty input and missing required columns, clean the IDs, remove missing or repeated IDs, parse dates and check status and priority labels. I convert durations to numbers and exclude invalid or negative values. The validation report distinguishes a legitimate blank on unfinished work from a missing time on a completed case.

### 11. How do you calculate the mandatory operations metrics?

I use `nunique()` on issue IDs and `value_counts()` for statuses, categories and teams. Open plus In Progress gives 12 unresolved. Resolved plus Closed gives 72 completed. Access & Login leads with 24, and IT Support has 34. I filter with `isin()`, remove unusable durations and call `mean()` on the remaining 72 values. The result is 22.23 hours.

### 12. Why use pandas for arithmetic?

I can show the exact rows that went into a figure. If someone questions the average, I can reproduce the sum, the count and the rounding. The same functions supply the tables and report, so a differently worded question doesn't change the calculation.

### 13. What extra analysis did you do, and what did it tell you?

I converted report dates to calendar months, counted them and sorted them chronologically. Volume rose from 25 to 30, then eased to 29. I also counted by region. North had 28 of 84. I'd check regional user populations before concluding that people in North experience issues more often.

### 14. How is the HTML report generated independently of chat?

`generate_operations_report` takes the validated DataFrame. It calls `calculate_core_issue_metrics` and `calculate_fr06_metrics`, then passes the results to `build_operations_html_report`. The template fills in the dates, metrics, findings and tables. The chat answer isn't an input. After changing datasets, I regenerate the report before sending.

### 15. What is a webhook, and how does Gradio call it?

It's an HTTP endpoint that starts a workflow. The Gradio button calls `send_report_email`, which uses `requests.post` with JSON and a 20-second timeout. The URL comes from `N8N_WEBHOOK_URL`. Publishing the workflow registers its production route.

### 16. What's in the payload, and how does IF/ELSE validation work?

The webhook receives `recipient`, `report_title` and `html_report`. I joined three checks with AND. The recipient must look like a single email address, the title must contain text on one line and the HTML body must contain more than whitespace. All three must be strings. True goes to SMTP and then confirmation. False returns HTTP 400 with a JSON error. That status matters because Atlas treats any 2xx response as success.

### 17. What happens if the address is invalid, the report is empty or delivery fails?

An empty report or malformed address stops the request in Python. If someone bypasses the form, n8n checks the payload again and returns HTTP 400 on failure. An SMTP failure prevents the confirmation node from running. Atlas reports connection errors, timeouts and non-2xx responses separately. After a timeout I check the execution and inbox before resending, since SMTP acceptance alone doesn't guarantee inbox delivery.

### 18. How did you check accuracy and debug a real failure?

For the SOP I compare each claim with the exact source rule. For the CSV I independently reconcile the four status counts and divide 1,600.5 by 72. I compare those results with the preview and received email when available. One real failure was the missing n8n listener. I checked ports, started the container, published the workflow and verified the registered POST route.

### 19. How do you protect credentials and sensitive information?

The model key and webhook URL are read from the environment. `.env` is listed in `.gitignore`, and the SMTP password is stored in n8n. I keep secrets out of screenshots, logs shown on camera and example settings. The current endpoint uses a local binding. For shared access I'd add authenticated HTTPS, store the webhook secret separately and redact URLs in error messages.

### 20. What would you improve for a larger deployment?

The IF node checks the request format. It can't tell who is allowed to send a report or receive one. I'd add webhook authentication and recipient permissions. For larger files I'd load data in batches and store validated issues in a database. For multiple SOPs I'd keep document IDs, versions and page references in separate or filtered indexes. I'd also ask for clarification on mixed questions and keep a small test set of known policies and expected totals to catch regressions.
