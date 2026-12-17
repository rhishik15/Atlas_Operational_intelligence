# Atlas Operations Intelligence Assistant

**Northstar Systems · Operations Intelligence · Rhishik Chatterjee**

> **Video walkthrough** — [Watch the 10-minute demonstration](REPLACE_WITH_PUBLIC_VIDEO_URL)
<!-- Replace REPLACE_WITH_PUBLIC_VIDEO_URL with the full share URL. Check that it opens while signed out. -->

“Who handles login problems?” and “How many login problems did we have?” sound like similar questions. At Northstar Systems, the first answer comes from the operations manual. The second comes from the issue log.

I built Atlas so an operations coordinator can look up a procedure, a team lead can check the workload, and a manager can receive the results by email. The app shows the passages behind a policy answer and the counts behind a report.

Northstar Systems is a fictional company. The figures below come from the supplied training data.

## What the sample data shows

The issue log covers **2 August to 31 October 2026**. Each row represents one issue.

| Question | Result |
| --- | --- |
| How many issues were reported? | 84 unique issues |
| How many still need attention? | 12 outstanding, including 5 Open and 7 In Progress |
| How many were completed? | 72 completed, including 60 Resolved and 12 Closed |
| Which category came up most often? | Access & Login, 24 issues (28.6%) |
| Which team handled the most cases? | IT Support, 34 issues |
| How long did completed issues take on average? | 22.23 hours |
| How did volume change by month? | August 25, September 30, October 29 |
| Where were issues reported? | North 28, East 19, West 19, South 18 |

One detail worth checking is the gap between the 24 login issues and IT Support's 34 cases. The same team also handled all 10 equipment issues. For a workload review, I'd look at both categories before deciding where extra support would help.

## How Atlas works

```mermaid
flowchart TD
    Q[Question in Gradio] --> R{Python keyword router}
    SOP[Operations SOP] --> I[MiniLM embeddings and FAISS index]
    R -->|Procedure| I
    I --> L[LangChain prompt and DeepSeek]
    L --> E[Answer with source passages]
    CSV[CSV or Excel] --> V[Validated pandas data]
    R -->|Numbers| V
    V --> M[Metrics and trend tables]
    V --> H[HTML performance report]
    H -->|Send Email| W[n8n POST webhook]
    W --> D{Valid request?}
    D -->|Yes| S[Send via SMTP]
    D -->|No| F[HTTP 400 with error details]
    S --> C[Confirm SMTP submission]
    C --> G[Gradio feedback]
    F --> G
```

### Looking up a procedure

Atlas extracts text from a PDF or TXT file and splits it into passages of up to 800 characters, with up to 150 characters of overlap. A local MiniLM model embeds the passages. FAISS searches for up to four passages related to the question.

LangChain gives DeepSeek the question and those excerpts. This approach is called retrieval-augmented generation, or RAG. The prompt asks the model to use only the supplied text and acknowledge missing information. The excerpts stay visible so the user can check the answer, even if the model request fails.

### Counting issues and preparing the report

Pandas checks the nine required columns, trims IDs, drops rows with missing IDs and keeps the first occurrence of each repeated ID. The validation panel flags unrecognized labels and invalid dates. Monthly totals use valid report dates.

A blank resolution time on an open case means the work is unfinished. Counting it as zero would bring the sample average down to 19.05 hours. Atlas uses only Resolved or Closed cases with valid, nonnegative durations. The sample calculation is **1,600.5 hours ÷ 72 cases = 22.23 hours**.

The report button recalculates the metrics from the validated table. The earliest and latest valid report dates set the period. The same HTML appears in the preview and the email, regardless of the last question asked.

## Run Atlas locally

### 1. Prepare the project

Open a terminal in the project folder. These commands use macOS or Linux. You'll need Python 3 with `venv` and `pip`. The project was developed with Python 3.14.

```bash
python3 -m venv .Atlasvenv
source .Atlasvenv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

The first SOP upload may take longer while the embedding model downloads. Use CSV or XLSX for the simplest setup. Older XLS files may also require `xlrd`.

### 2. Configure the model

Open the local `.env` file. Choose one configuration for SOP answers. The pandas analysis and HTML report can run independently of the model.

**Local DeepSeek with Ollama** — Start [Ollama](https://ollama.com/download) and download the model once.

```bash
ollama pull deepseek-r1:1.5b
```

Use these values in `.env`. The local client requires a nonempty API key field, so `ollama` is a placeholder.

```dotenv
DEEPSEEK_API_KEY=ollama
DEEPSEEK_BASE_URL=http://127.0.0.1:11434/v1
DEEPSEEK_MODEL=deepseek-r1:1.5b
N8N_WEBHOOK_URL=http://localhost:5678/webhook/atlas-operations-report
```

**Hosted DeepSeek** — Use your provider key, base URL and an available chat model ID in the three `DEEPSEEK_` fields. Keep the webhook URL pointed at your n8n instance. Restart Atlas after changing settings.

### 3. Start the application

```bash
python app.py
```

Open [Atlas in your browser](http://127.0.0.1:7860/) or use the URL printed by Gradio.

| Input | What to upload |
| --- | --- |
| Issue log | [operations_issues.csv](extracted_folder/operations_issues.csv) |
| Operations manual | `operations_sop.pdf` from the supplied Northstar sample package. The local upload directory is excluded from Git. |

For another issue log, use these column names in the header.

```text
issue_id,reported_at,region,team,issue_category,priority,status,resolution_time_hours,issue_description
```

### 4. Try the three tabs

1. **Upload Files & Ask Questions** — Select the issue log and click **Upload & Validate Issues Data**. Upload the SOP separately and click **Process SOP & Build Vector Store**. Ask a question and check the route and evidence.
2. **Operational Metrics & Trends** — Click **Calculate Core Issue Metrics**, then **Run Workload & Performance Analysis**. Compare the two summaries with the sample figures above.
3. **Performance Report & Email Delivery** — Click **Generate Atlas Operations Performance Report**. Review the preview and regenerate it whenever you replace the dataset. To send it, complete the n8n setup below and use an authorized test inbox.

Atlas also saves a local copy at `extracted folder/atlas_operations_performance_report.html`.

## Set up email delivery with n8n

The workflow runs separately from Python. For a new local installation, start Docker Desktop and run the following command once. If you already created a container named `n8n`, start it with `docker start n8n`.

```bash
docker run -d --name n8n \
  -p 127.0.0.1:5678:5678 \
  -v n8n_data:/home/node/.n8n \
  n8nio/n8n
```

Open [n8n](http://localhost:5678/) and create a workflow called **Atlas Operations Report Email**. The five nodes below describe the setup used for this project.

| Node | Configuration |
| --- | --- |
| **Receive Atlas report** | Webhook with method `POST`, path `atlas-operations-report` and response mode **Using Respond to Webhook Node**. |
| **Valid report request?** | IF with three conditions joined by **AND**. Require a single email address, a nonblank single-line title and a nonblank HTML body. Reject missing or non-string fields. |
| **Send report via SMTP** | Connect the **true** output. Select an SMTP credential, enter the authorized sender address and choose HTML format. Use the field mappings below. |
| **Confirm submission** | Connect after Send Email. Respond to Webhook with HTTP 200 and JSON `{"status":"success","message":"SMTP server accepted the report for delivery."}`. |
| **Return validation error** | Connect the **false** output. Respond to Webhook with HTTP 400 and a JSON error describing the required fields. |

In the Send Email node, use **Expression** mode for these three fields.

| Email field | Expression |
| --- | --- |
| To | `{{ $json.body.recipient }}` |
| Subject | `{{ $json.body.report_title }}` |
| HTML | `{{ $json.body.html_report }}` |

Publish the workflow and check that its **Production URL** matches `N8N_WEBHOOK_URL`. The Gradio button sends a JSON POST and waits up to 20 seconds. A successful response confirms SMTP submission. Open the recipient's inbox to verify delivery and formatting.

## Checks you can repeat

| Try this | Expected result |
| --- | --- |
| Ask “Who is responsible for Access & Login issues according to the SOP?” | IT Support, with the ownership table in section 2 as evidence. |
| Ask “How should Critical issues be escalated?” | Notify the Operations Lead immediately, involve the owning team and reassess impact. The one-hour target applies to the first response. |
| Ask “What is the 24/7 support phone number in the SOP?” | The answer should acknowledge that the number cannot be verified. Check section 8. |
| Ask “How many issues are unresolved?” | 12, made up of 5 Open and 7 In Progress. |
| Upload a copy of the CSV without `issue_id` | Validation identifies the missing column. |
| Generate a report after asking about one metric | The complete report includes the period, status counts, category, team, average, findings and trend tables. |
| Click Send Email before generating a report | Atlas asks you to generate the report first. |
| Enter `test@` after generating a report | Gradio displays an invalid-address error and stops the request locally. |

To exercise the false branch in n8n directly, run this deliberately invalid request against the published local workflow.

```bash
curl -i -X POST http://localhost:5678/webhook/atlas-operations-report \
  -H 'Content-Type: application/json' \
  -d '{"recipient":"test@","report_title":"Validation check","html_report":"<p>Test</p>"}'
```

Expect **HTTP 400** and a JSON error. The SMTP node should be skipped.

## Screenshots

<!-- Replace each italic placeholder with a Markdown image using a repository-relative path. Example: ![Atlas issue validation](screenshots/01-validation.png) -->

### Application

*Screenshot 1 — File uploads, validation report and five-row preview.*

*Screenshot 2 — SOP question, generated answer and supporting passage.*

*Screenshot 3 — A pandas question, status breakdown and workload tables.*

*Screenshot 4 — HTML report preview with the date range, findings and trends.*

### n8n automation

*Screenshot 5 — Published five-node workflow with the true and false branches visible.*

*Screenshot 6 — Successful workflow execution showing the SMTP and confirmation steps.*

### Email delivery

*Screenshot 7 — Gradio success feedback after submitting the report.*

*Screenshot 8 — Received email with the subject, reporting period and formatted tables visible.*

### Error handling

*Screenshot 9 — Invalid recipient message in Gradio.*

*Screenshot 10 — HTTP 400 response from the webhook and the n8n validation error branch.*

## Project files

| File | Responsibility |
| --- | --- |
| [app.py](app.py) | Gradio tabs, button callbacks and session state |
| [backend.py](backend.py) | Validation, SOP retrieval, routing, calculations, HTML generation and webhook requests |
| [requirements.txt](requirements.txt) | Python dependencies |
| [.env.example](.env.example) | Configuration template for local setup |
| [ATLAS_VIDEO_SCRIPT.md](ATLAS_VIDEO_SCRIPT.md) | Screen-share walkthrough and interview questions |

## Lessons and limitations

During setup, Atlas could preview a report while email delivery failed. Checking the two services separately helped isolate the problem. Gradio was running on port 7860, but the n8n listener and published webhook on port 5678 still needed to be set up.

The question router uses keywords, so a question mixing procedure and arithmetic can take the wrong route. Asking two short questions works better. I'd add a clarification step for mixed requests.

The webhook runs on the local machine. Its IF node checks the request format. Before opening it to a wider team, I'd add authentication and control who can receive reports. Keep real keys in the local `.env` file and mail credentials in n8n. Hide passwords, tokens, private addresses and sensitive URLs in the screenshots and recording.
