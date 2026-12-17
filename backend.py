import os
import shutil
from langchain_huggingface import HuggingFaceEmbeddings
import pandas as pd

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_community.vectorstores import FAISS
from langchain_text_splitters import RecursiveCharacterTextSplitter


from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI


import html
import re
import requests

load_dotenv()

SAVE_DIR = "extracted folder"
REQUIRED_COLUMNS = [
    "issue_id",
    "reported_at",
    "region",
    "team",
    "issue_category",
    "priority",
    "status",
    "resolution_time_hours",
    "issue_description",
]

VALID_STATUSES = ["Open", "In Progress", "Resolved", "Closed"]
VALID_PRIORITIES = ["Low", "Medium", "High", "Critical"]

FAISS_INDEX_DIR = "faiss_index"
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

_EMBEDDING_CACHE = None


# --- FR-01: Ingestion & Initial Assessment ---


def save_uploaded_file(file):
  """Saves an uploaded file into 'extracted folder' and returns its path and name."""
  os.makedirs(SAVE_DIR, exist_ok=True)
  source_path = getattr(file, "name", file)
  filename = os.path.basename(source_path)
  destination = os.path.join(SAVE_DIR, filename)
  shutil.copy(source_path, destination)
  return destination, filename


def load_dataframe(filepath):
  """Loads a CSV or Excel file into a pandas DataFrame."""
  lower_path = filepath.lower()
  if lower_path.endswith(".csv"):
    return pd.read_csv(filepath)
  elif lower_path.endswith((".xlsx", ".xls")):
    return pd.read_excel(filepath)
  else:
    raise ValueError("Unsupported file format. Please upload a CSV or Excel file.")


def get_dataset_overview(df):
  """Extracts record count, columns, reporting period, and unique categorical values."""
  overview = {
      "num_records": len(df),
      "columns": list(df.columns),
  }

  # Reporting period
  if "reported_at" in df.columns:
    parsed_dates = pd.to_datetime(df["reported_at"], errors="coerce")
    overview["invalid_dates"] = int(parsed_dates.isna().sum())
    if parsed_dates.notna().any():
      overview["reporting_period"] = f"{parsed_dates.min().date()} to {parsed_dates.max().date()}"
    else:
      overview["reporting_period"] = "No valid dates found"
  else:
    overview["reporting_period"] = "Column 'reported_at' missing"
    overview["invalid_dates"] = "N/A"

  # Unique values for key operational fields
  for col in ["issue_category", "team", "priority", "status", "region"]:
    if col in df.columns:
      overview[col] = ", ".join(map(str, df[col].dropna().unique()))
    else:
      overview[col] = "Column missing"

  return overview


def inspect_data_quality(df):
  """Inspects issue_id, resolution_time_hours, and missing values across columns."""
  quality = {}

  # Check issue_id
  if "issue_id" in df.columns:
    quality["missing_ids"] = int(df["issue_id"].isna().sum())
    quality["duplicate_ids"] = int(df["issue_id"].duplicated().sum())
  else:
    quality["missing_ids"] = "Column missing"
    quality["duplicate_ids"] = "Column missing"

  # Check resolution_time_hours
  if "resolution_time_hours" in df.columns:
    raw_res = df["resolution_time_hours"]
    numeric_res = pd.to_numeric(raw_res, errors="coerce")

    quality["blank_res"] = int(raw_res.isna().sum())
    quality["malformed_res"] = int((raw_res.notna() & numeric_res.isna()).sum())
    quality["negative_res"] = int((numeric_res < 0).sum())

    if "status" in df.columns:
      completed_mask = df["status"].isin(["Resolved", "Closed"])
      quality["missing_on_completed"] = int((completed_mask & numeric_res.isna()).sum())
    else:
      quality["missing_on_completed"] = "N/A"
  else:
    quality["blank_res"] = "Column missing"
    quality["malformed_res"] = "Column missing"
    quality["negative_res"] = "Column missing"
    quality["missing_on_completed"] = "Column missing"

  # Missing counts per column
  missing_counts = df.isna().sum()
  quality["missing_by_column"] = {
      col: int(cnt) for col, cnt in missing_counts.items() if cnt > 0
  }

  return quality


def format_assessment_report(filename, overview, quality):
  """Formats the overview and quality dictionaries into a readable text report."""
  if quality["missing_by_column"]:
    missing_text = "\n".join(
        f"  - {col}: {cnt}" for col, cnt in quality["missing_by_column"].items()
    )
  else:
    missing_text = "  None"

  return (
      f"File Saved: {SAVE_DIR}/{filename}\n"
      f"Total Records: {overview['num_records']}\n"
      f"Available Fields ({len(overview['columns'])}): {', '.join(overview['columns'])}\n"
      f"Reporting Period: {overview['reporting_period']} (Invalid dates: {overview['invalid_dates']})\n\n"
      f"--- Unique Values ---\n"
      f"Categories: {overview['issue_category']}\n"
      f"Teams: {overview['team']}\n"
      f"Priorities: {overview['priority']}\n"
      f"Statuses: {overview['status']}\n"
      f"Regions: {overview['region']}\n\n"
      f"--- Data Completeness & Inspection ---\n"
      f"issue_id -> Missing: {quality['missing_ids']} | Duplicates: {quality['duplicate_ids']}\n"
      f"resolution_time_hours -> Blank: {quality['blank_res']} | Malformed: {quality['malformed_res']} | Negative: {quality['negative_res']}\n"
      f"Missing resolution time on Resolved/Closed issues: {quality['missing_on_completed']}\n"
      f"Missing values by column:\n{missing_text}"
  )


# --- FR-02: Data Validation & Preparation ---


def validate_required_columns(df):
  """Returns a list of any missing required columns."""
  return [col for col in REQUIRED_COLUMNS if col not in df.columns]


def validate_issue_ids(df):
  """Removes rows with missing or duplicate issue_id to keep one row per issue."""
  df = df.copy()
  cleaned_ids = df["issue_id"].astype("string").str.strip().replace("", pd.NA)
  df["issue_id"] = cleaned_ids

  missing_mask = df["issue_id"].isna()
  missing_count = int(missing_mask.sum())
  df = df[~missing_mask]

  duplicate_mask = df["issue_id"].duplicated(keep="first")
  duplicate_count = int(duplicate_mask.sum())
  df = df[~duplicate_mask].reset_index(drop=True)

  notes = []
  if missing_count > 0:
    notes.append(f"Removed {missing_count} row(s) with missing issue_id.")
  if duplicate_count > 0:
    notes.append(f"Removed {duplicate_count} duplicate issue_id row(s).")

  return df, notes


def parse_and_validate_dates(df):
  """Parses reported_at into datetime and adds reported_month (YYYY-MM)."""
  df = df.copy()
  df["reported_at"] = pd.to_datetime(df["reported_at"], errors="coerce")
  invalid_dates = int(df["reported_at"].isna().sum())

  df["reported_month"] = df["reported_at"].dt.to_period("M").astype(str)
  df.loc[df["reported_at"].isna(), "reported_month"] = pd.NA

  notes = []
  if invalid_dates > 0:
    notes.append(f"Found {invalid_dates} row(s) with invalid/missing reported_at dates.")

  return df, notes


def validate_status_and_priority(df):
  """Trims categorical text columns and flags unexpected status or priority values."""
  df = df.copy()
  for col in ["region", "team", "issue_category", "priority", "status"]:
    df[col] = df[col].astype("string").str.strip().replace("", pd.NA)

  invalid_statuses = set(df["status"].dropna().unique()) - set(VALID_STATUSES)
  invalid_priorities = set(df["priority"].dropna().unique()) - set(VALID_PRIORITIES)

  notes = []
  if invalid_statuses:
    notes.append(f"Unexpected status values: {', '.join(sorted(invalid_statuses))}")
  if invalid_priorities:
    notes.append(f"Unexpected priority values: {', '.join(sorted(invalid_priorities))}")

  missing_status = int(df["status"].isna().sum())
  missing_priority = int(df["priority"].isna().sum())
  if missing_status > 0:
    notes.append(f"Found {missing_status} row(s) with missing status.")
  if missing_priority > 0:
    notes.append(f"Found {missing_priority} row(s) with missing priority.")

  return df, notes


def validate_resolution_times(df):
  """Validates numeric resolution times while preserving blanks on unresolved issues."""
  df = df.copy()
  cleaned_raw = df["resolution_time_hours"].astype("string").str.strip().replace("", pd.NA)
  numeric_res = pd.to_numeric(cleaned_raw, errors="coerce").astype(float)

  malformed_count = int((cleaned_raw.notna() & numeric_res.isna()).sum())
  negative_mask = numeric_res < 0
  negative_count = int(negative_mask.sum())

  # Never fabricate 0s for invalid or missing durations
  numeric_res = numeric_res.mask(negative_mask)
  df["resolution_time_hours"] = numeric_res

  completed_mask = df["status"].isin(["Resolved", "Closed"])
  unresolved_mask = df["status"].isin(["Open", "In Progress"])

  missing_on_completed = int((completed_mask & df["resolution_time_hours"].isna()).sum())
  legit_blanks = int((unresolved_mask & df["resolution_time_hours"].isna()).sum())

  notes = [
      f"Preserved {legit_blanks} legitimate blank resolution time(s) for Open/In Progress issues."
  ]
  if malformed_count > 0:
    notes.append(f"Converted {malformed_count} non-numeric resolution_time_hours value(s) to NaN.")
  if negative_count > 0:
    notes.append(f"Converted {negative_count} negative resolution_time_hours value(s) to NaN.")
  if missing_on_completed > 0:
    notes.append(
        f"Warning: {missing_on_completed} Resolved/Closed issue(s) have missing/invalid resolution times."
    )

  return df, notes


def validate_and_prepare_dataset(df):
  """Runs all FR-02 checks and returns (clean_df, is_valid, validation_report)."""
  if df is None or df.empty:
    return None, False, "Validation Failed: The uploaded file has no rows."

  missing_cols = validate_required_columns(df)
  if missing_cols:
    return (
        None,
        False,
        f"Validation Failed: Missing required columns -> {', '.join(missing_cols)}",
    )

  initial_rows = len(df)
  all_notes = []

  df, id_notes = validate_issue_ids(df)
  all_notes.extend(id_notes)

  df, date_notes = parse_and_validate_dates(df)
  all_notes.extend(date_notes)

  df, field_notes = validate_status_and_priority(df)
  all_notes.extend(field_notes)

  df, res_notes = validate_resolution_times(df)
  all_notes.extend(res_notes)

  if df.empty:
    return None, False, "Validation Failed: No valid issue records remain after cleaning."

  lines = [
      "Validation Status: PASSED",
      f"Initial Rows: {initial_rows} | Valid Unique Issues Ready: {len(df)}",
      "--- Validation Notes ---",
  ]
  lines.extend(f"- {note}" for note in all_notes)

  return df, True, "\n".join(lines)

#-----------------FR-03---------------------

def get_local_embeddings():

  global _EMBEDDING_CACHE
  if _EMBEDDING_CACHE is None:
    _EMBEDDING_CACHE = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL_NAME)
  return _EMBEDDING_CACHE

def extract_document_text(filepath):
  """Extracts text documents from an uploaded PDF or TXT file."""
  lower_path = filepath.lower()
  if lower_path.endswith(".pdf"):
    loader = PyPDFLoader(filepath)
  elif lower_path.endswith(".txt"):
    loader = TextLoader(filepath, encoding="utf-8")
  else:
    raise ValueError("Unsupported document format. Please upload a PDF or TXT file.")

  documents = loader.load()
  # Keep only pages/sections that actually contain text
  non_empty_docs = [doc for doc in documents if doc.page_content and doc.page_content.strip()]

  if not non_empty_docs:
    raise ValueError("No readable text could be extracted from the uploaded document.")

  return non_empty_docs


def split_documents_into_chunks(documents, chunk_size = 800, chunk_overlap=150):

  splitter = RecursiveCharacterTextSplitter(
    chunk_size=chunk_size,
    chunk_overlap=chunk_overlap,
    separators=["\n\n", "\n", ". ", " ", ""],
  )
  return splitter.split_documents(documents)

def build_vector_store(chunks, persist_dir=FAISS_INDEX_DIR):
  embeddings = get_local_embeddings()
  vector_store = FAISS.from_documents(chunks, embeddings)
  vector_store.save_local(persist_dir)
  return vector_store


def retrieve_relevant_passages(vector_store, query, k=4):
  """Retrieves the top-k most relevant SOP passages for a given query."""
  if vector_store is None:
    return []
  if not query or not query.strip():
    return []
  return vector_store.similarity_search(query.strip(), k=k)


def format_retrieved_passages(passages):
  """Formats retrieved Document chunks cleanly for inspection in the UI."""
  if not passages:
    return "No relevant passages found."

  formatted = []
  for idx, doc in enumerate(passages, start=1):
    page = doc.metadata.get("page")
    page_label = f"Page {page + 1}" if isinstance(page, int) else "Text Document"
    snippet = doc.page_content.strip()
    formatted.append(f"--- Passage {idx} ({page_label}) ---\n{snippet}")

  return "\n\n".join(formatted)



# --- Main Handler for Gradio ---


def process_uploaded_dataset(file):
  """Main handler connected to Gradio: runs FR-01 assessment and FR-02 validation."""
  if file is None:
    return "No file uploaded.", "Validation skipped.", None, None

  try:
    filepath, filename = save_uploaded_file(file)
    raw_df = load_dataframe(filepath)

    # FR-01: Initial Assessment
    overview = get_dataset_overview(raw_df)
    quality = inspect_data_quality(raw_df)
    assessment_report = format_assessment_report(filename, overview, quality)

    # FR-02: Validation & Preparation
    clean_df, is_valid, validation_report = validate_and_prepare_dataset(raw_df)
    if not is_valid:
      return assessment_report, validation_report, None, None

    return assessment_report, validation_report, clean_df.head(), clean_df
  except Exception as e:
    return f"Error processing file: {e}", "Validation Failed.", None, None


#---------fr03--------
def process_uploaded_sop(file):
  """Main Gradio handler for FR-03: saves SOP, chunks it, and builds the FAISS store."""
  if file is None:
    return "No SOP document uploaded.", None

  try:
    filepath, filename = save_uploaded_file(file)
    documents = extract_document_text(filepath)
    chunks = split_documents_into_chunks(documents)
    vector_store = build_vector_store(chunks)

    status = (
        f"SOP Processed Successfully\n"
        f"File Saved: {SAVE_DIR}/{filename}\n"
        f"Pages / Sections Extracted: {len(documents)}\n"
        f"Total Chunks Indexed: {len(chunks)}\n"
        f"Embedding Model: {EMBEDDING_MODEL_NAME}\n"
        f"Vector Store: FAISS (saved to '{FAISS_INDEX_DIR}/')"
    )
    return status, vector_store
  except Exception as e:
    return f"Error processing SOP document: {e}", None


def test_sop_retrieval(query, vector_store):
  """Gradio handler to test FR-03 passage retrieval before wiring up DeepSeek."""
  if vector_store is None:
    return "Please upload and process an SOP document first."
  if not query or not query.strip():
    return "Please enter a question to test retrieval."

  passages = retrieve_relevant_passages(vector_store, query, k=4)
  return format_retrieved_passages(passages)

#--------------Fr 04 --------------


# --- FR-04: AI-Powered Operations Procedure Question Answering ---


def get_deepseek_llm(temperature=0.0):
  """Initializes the DeepSeek chat model via LangChain using environment variables."""
  api_key = os.getenv("DEEPSEEK_API_KEY")
  if not api_key:
    raise ValueError(
        "DEEPSEEK_API_KEY is not set. Add it to your .env file and restart the app."
    )

  base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
  model_name = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

  return ChatOpenAI(
    model=model_name,
    api_key=api_key,
    base_url=base_url,
    temperature=temperature,
    extra_body={"thinking": {"type": "disabled"}},
    )


def build_sop_qa_prompt():
  """Creates a strictly grounded prompt template for SOP question answering."""
  system_instruction = (
      "You are the Atlas Operations Intelligence Assistant for Northstar Systems.\n"
      "Answer the user's question using ONLY the provided Operations SOP excerpts below.\n\n"
      "Strict Rules:\n"
      "1. Do not use outside knowledge or invent policies, team mappings, escalation steps, SLAs, or contact numbers.\n"
      "2. If the exact information requested is not present in the provided SOP excerpts, clearly state: "
      "'This information cannot be verified from the uploaded Operations SOP.'\n"
      "3. Keep answers clear, concise, and structured using bullet points when listing steps or rules.\n"
      "4. Reference the SOP page numbers from the context where helpful."
  )

  return ChatPromptTemplate.from_messages([
      ("system", system_instruction),
      (
          "human",
          "Operations SOP Context:\n{context}\n\n"
          "Question:\n{question}\n\n"
          "Grounded Answer:",
      ),
  ])


def format_context_for_llm(passages):
  """Combines retrieved FAISS Document chunks into a labeled context block."""
  blocks = []
  for idx, doc in enumerate(passages, start=1):
    page = doc.metadata.get("page")
    page_label = f"Page {page + 1}" if isinstance(page, int) else "Document"
    blocks.append(f"[Excerpt {idx} - {page_label}]\n{doc.page_content.strip()}")
  return "\n\n".join(blocks)


def answer_sop_question(query, vector_store, k=4):
    """Main FR-04 handler: retrieves SOP chunks first, then generates a grounded DeepSeek answer."""
    if vector_store is None:
        return "Please upload and process the Operations SOP document first.", ""
    if not query or not query.strip():
        return "Please enter a question about the Operations SOP.", ""

    # Step 1: Retrieve relevant SOP chunks locally from FAISS
    try:
        passages = retrieve_relevant_passages(vector_store, query, k=k)
        if not passages:
            return (
                "This information cannot be verified from the uploaded Operations SOP.",
                "No matching passages retrieved.",
            )
        sources_text = format_retrieved_passages(passages)
    except Exception as e:
        return f"Error retrieving SOP passages: {e}", ""

    # Step 2: Call DeepSeek API (still returns sources_text if the API fails)
    try:
        context = format_context_for_llm(passages)
        prompt = build_sop_qa_prompt()
        llm = get_deepseek_llm(temperature=0.0)

        chain = prompt | llm | StrOutputParser()
        answer = chain.invoke({"context": context, "question": query.strip()})
        return answer, sources_text
    except Exception as e:
        error_msg = str(e)
        if "402" in error_msg or "Insufficient Balance" in error_msg:
            return (
                "DeepSeek API Error (402 - Insufficient Balance): Could not generate an AI answer, "
                "but the matching SOP excerpts retrieved from FAISS are shown below.",
                sources_text,
            )
        return (
            f"Error generating SOP answer: {error_msg}\n\n"
            "The retrieved SOP excerpts are still shown below.",
            sources_text,
        )

#------------fr05--------------

# --- FR-05: Core Operational Issue Analysis ---


def calculate_core_issue_metrics(df):
    """Calculates all mandatory FR-05 issue volume and status counts using pandas."""
    if df is None or df.empty:
        return None

    # Deduplicate by issue_id as an extra safeguard
    unique_df = df.dropna(subset=["issue_id"]).drop_duplicates(subset=["issue_id"])
    status_counts = unique_df["status"].value_counts()

    total_issues = int(unique_df["issue_id"].nunique())
    open_count = int(status_counts.get("Open", 0))
    in_progress_count = int(status_counts.get("In Progress", 0))
    resolved_count = int(status_counts.get("Resolved", 0))
    closed_count = int(status_counts.get("Closed", 0))

    unresolved_count = open_count + in_progress_count
    completed_count = resolved_count + closed_count

    # Include reporting period for context
    if "reported_at" in unique_df.columns and unique_df["reported_at"].notna().any():
        start_date = unique_df["reported_at"].min().strftime("%Y-%m-%d")
        end_date = unique_df["reported_at"].max().strftime("%Y-%m-%d")
        reporting_period = f"{start_date} to {end_date}"
    else:
        reporting_period = "Unavailable"

    return {
        "reporting_period": reporting_period,
        "total_issues": total_issues,
        "open": open_count,
        "in_progress": in_progress_count,
        "resolved": resolved_count,
        "closed": closed_count,
        "unresolved": unresolved_count,
        "completed": completed_count,
    }


def build_status_breakdown_table(metrics):
    """Builds a structured DataFrame separating Unresolved vs. Completed statuses."""
    total = metrics["total_issues"] or 1  # avoid division by zero

    rows = [
        {
            "Status": "Open",
            "Group": "Unresolved",
            "Issue Count": metrics["open"],
            "Share (%)": round((metrics["open"] / total) * 100, 1),
        },
        {
            "Status": "In Progress",
            "Group": "Unresolved",
            "Issue Count": metrics["in_progress"],
            "Share (%)": round((metrics["in_progress"] / total) * 100, 1),
        },
        {
            "Status": "Resolved",
            "Group": "Completed",
            "Issue Count": metrics["resolved"],
            "Share (%)": round((metrics["resolved"] / total) * 100, 1),
        },
        {
            "Status": "Closed",
            "Group": "Completed",
            "Issue Count": metrics["closed"],
            "Share (%)": round((metrics["closed"] / total) * 100, 1),
        },
    ]
    return pd.DataFrame(rows)


def format_core_metrics_summary(metrics):
    """Formats FR-05 metrics into a clear operational summary."""
    return (
        f"Reporting Period: {metrics['reporting_period']}\n"
        f"Total Reported Issues: {metrics['total_issues']}\n\n"
        f"--- Unresolved Issues (Requires Attention): {metrics['unresolved']} ---\n"
        f"  - Open: {metrics['open']}\n"
        f"  - In Progress: {metrics['in_progress']}\n\n"
        f"--- Completed Issues: {metrics['completed']} ---\n"
        f"  - Resolved: {metrics['resolved']}\n"
        f"  - Closed: {metrics['closed']}"
    )


def get_core_metrics_overview(df):
    """Gradio handler: returns the FR-05 text summary and status breakdown table."""
    if df is None or df.empty:
        return "Please upload and validate the operational issues dataset in Tab 1 first.", None

    metrics = calculate_core_issue_metrics(df)
    summary = format_core_metrics_summary(metrics)
    breakdown_df = build_status_breakdown_table(metrics)
    return summary, breakdown_df


def answer_core_issue_question(query, df):
    """Answers natural-language FR-05 volume and status questions directly from pandas."""
    if df is None or df.empty:
        return "Please upload and validate the operational issues dataset in Tab 1 first."
    if not query or not query.strip():
        return "Please enter a question about issue volumes or statuses."

    metrics = calculate_core_issue_metrics(df)
    q = query.lower().strip()

    # Check combined Resolved/Closed or Completed first
    if ("resolved" in q and "closed" in q) or "completed" in q:
        return (
            f"Total Completed (Resolved + Closed) Issues: {metrics['completed']} "
            f"(Resolved: {metrics['resolved']}, Closed: {metrics['closed']})."
        )
    if "unresolved" in q or "pending" in q or "remaining" in q:
        return (
            f"Total Unresolved Issues: {metrics['unresolved']} "
            f"(Open: {metrics['open']}, In Progress: {metrics['in_progress']})."
        )
    if "in progress" in q or "in-progress" in q:
        return f"Issues currently In Progress: {metrics['in_progress']}."
    if "open" in q:
        return f"Issues currently Open: {metrics['open']}."
    if "resolved" in q:
        return f"Issues currently Resolved: {metrics['resolved']}."
    if "closed" in q:
        return f"Issues currently Closed: {metrics['closed']}."
    if any(word in q for word in ["total", "how many", "reported", "all issues", "status", "breakdown", "summary"]):
        return format_core_metrics_summary(metrics)

    return (
        "Could not match that question to a core volume/status metric. "
        "Here is the full issue status summary:\n\n"
        + format_core_metrics_summary(metrics)
    )


# --- FR-06: Issue Category, Team Workload & Resolution Performance ---


def _get_unique_issues_df(df):
    """Helper to ensure one row per unique valid issue_id."""
    return df.dropna(subset=["issue_id"]).drop_duplicates(subset=["issue_id"]).copy()


def calculate_category_breakdown(df):
    """Groups issues by issue_category and identifies the most frequent category."""
    unique_df = _get_unique_issues_df(df)
    counts = (
        unique_df["issue_category"]
        .dropna()
        .value_counts()
        .reset_index()
    )
    counts.columns = ["Issue Category", "Issue Count"]

    if counts.empty:
        return counts, "Unavailable", 0

    total = len(unique_df) or 1
    counts["Share (%)"] = ((counts["Issue Count"] / total) * 100).round(1)

    max_count = int(counts["Issue Count"].max())
    top_categories = counts.loc[counts["Issue Count"] == max_count, "Issue Category"].tolist()
    top_label = ", ".join(top_categories)
    return counts, top_label, max_count


def calculate_team_workload(df):
    """Groups issues by team and identifies the team with the highest recorded workload."""
    unique_df = _get_unique_issues_df(df)
    counts = (
        unique_df["team"]
        .dropna()
        .value_counts()
        .reset_index()
    )
    counts.columns = ["Team", "Issue Count"]

    if counts.empty:
        return counts, "Unavailable", 0

    total = len(unique_df) or 1
    counts["Share (%)"] = ((counts["Issue Count"] / total) * 100).round(1)

    max_count = int(counts["Issue Count"].max())
    top_teams = counts.loc[counts["Issue Count"] == max_count, "Team"].tolist()
    top_label = ", ".join(top_teams)
    return counts, top_label, max_count


def calculate_average_resolution_time(df):
    """Calculates average resolution time (hours) using only Resolved/Closed issues with valid durations."""
    unique_df = _get_unique_issues_df(df)
    completed_df = unique_df[unique_df["status"].isin(["Resolved", "Closed"])].copy()
    unresolved_count = int(unique_df["status"].isin(["Open", "In Progress"]).sum())

    if completed_df.empty:
        return {
            "avg_hours": None,
            "valid_completed_count": 0,
            "total_completed_count": 0,
            "excluded_unresolved_count": unresolved_count,
        }

    numeric_times = pd.to_numeric(completed_df["resolution_time_hours"], errors="coerce")
    valid_times = numeric_times.dropna()
    valid_times = valid_times[valid_times >= 0]

    if valid_times.empty:
        avg_hours = None
    else:
        avg_hours = round(float(valid_times.mean()), 2)

    return {
        "avg_hours": avg_hours,
        "valid_completed_count": int(len(valid_times)),
        "total_completed_count": int(len(completed_df)),
        "excluded_unresolved_count": unresolved_count,
    }


def calculate_monthly_issue_counts(df):
    """Calculates chronological monthly issue counts using reported_at."""
    unique_df = _get_unique_issues_df(df)
    dates = pd.to_datetime(unique_df["reported_at"], errors="coerce").dropna()

    if dates.empty:
        return pd.DataFrame(columns=["Month", "Month Name", "Issue Count"])

    month_periods = dates.dt.to_period("M")
    monthly = month_periods.value_counts().sort_index().reset_index()
    monthly.columns = ["Period", "Issue Count"]
    monthly["Month"] = monthly["Period"].astype(str)
    monthly["Month Name"] = monthly["Period"].dt.strftime("%B %Y")

    return monthly[["Month", "Month Name", "Issue Count"]]


def calculate_region_issue_counts(df):
    """Calculates issue volumes across geographic regions."""
    unique_df = _get_unique_issues_df(df)
    counts = (
        unique_df["region"]
        .dropna()
        .value_counts()
        .reset_index()
    )
    counts.columns = ["Region", "Issue Count"]

    if counts.empty:
        return counts, "Unavailable", 0

    total = len(unique_df) or 1
    counts["Share (%)"] = ((counts["Issue Count"] / total) * 100).round(1)

    max_count = int(counts["Issue Count"].max())
    top_regions = counts.loc[counts["Issue Count"] == max_count, "Region"].tolist()
    top_label = ", ".join(top_regions)
    return counts, top_label, max_count


def calculate_fr06_metrics(df):
    """Aggregates all FR-06 metrics into a single dictionary (also reusable for FR-08 HTML reports)."""
    category_df, top_category, top_category_count = calculate_category_breakdown(df)
    team_df, top_team, top_team_count = calculate_team_workload(df)
    resolution_stats = calculate_average_resolution_time(df)
    monthly_df = calculate_monthly_issue_counts(df)
    region_df, top_region, top_region_count = calculate_region_issue_counts(df)

    return {
        "category_df": category_df,
        "top_category": top_category,
        "top_category_count": top_category_count,
        "team_df": team_df,
        "top_team": top_team,
        "top_team_count": top_team_count,
        "resolution": resolution_stats,
        "monthly_df": monthly_df,
        "region_df": region_df,
        "top_region": top_region,
        "top_region_count": top_region_count,
    }


def format_fr06_summary(metrics):
    """Formats FR-06 workload, resolution performance, and trend insights into readable text."""
    res = metrics["resolution"]
    if res["avg_hours"] is not None:
        res_line = (
            f"{res['avg_hours']} hours "
            f"(calculated across {res['valid_completed_count']} Resolved/Closed issues with valid durations; "
            f"{res['excluded_unresolved_count']} unresolved issues excluded)"
        )
    else:
        res_line = "Unavailable (no Resolved/Closed issues have valid resolution_time_hours)"

    monthly_df = metrics["monthly_df"]
    if not monthly_df.empty:
        monthly_text = " | ".join(
            f"{row['Month Name']}: {row['Issue Count']}"
            for _, row in monthly_df.iterrows()
        )
    else:
        monthly_text = "Unavailable"

    return (
        f"Most Frequent Issue Category: {metrics['top_category']} ({metrics['top_category_count']} issues)\n"
        f"Highest Workload Team: {metrics['top_team']} ({metrics['top_team_count']} issues — represents highest recorded issue volume)\n"
        f"Average Completed-Issue Resolution Time: {res_line}\n\n"
        f"Monthly Issue Trend: {monthly_text}\n"
        f"Leading Geographic Region: {metrics['top_region']} ({metrics['top_region_count']} issues)"
    )


def get_workload_and_trend_overview(df):
    """Gradio handler: returns FR-06 summary plus category, team, monthly, and regional tables."""
    if df is None or df.empty:
        msg = "Please upload and validate the operational issues dataset in Tab 1 first."
        return msg, None, None, None, None

    metrics = calculate_fr06_metrics(df)
    summary = format_fr06_summary(metrics)
    return (
        summary,
        metrics["category_df"],
        metrics["team_df"],
        metrics["monthly_df"],
        metrics["region_df"],
    )


def answer_workload_and_trend_question(query, df):
    """Answers natural-language FR-06 questions directly from pandas calculations."""
    if df is None or df.empty:
        return "Please upload and validate the operational issues dataset in Tab 1 first."
    if not query or not query.strip():
        return "Please enter a question about categories, team workloads, resolution times, months, or regions."

    metrics = calculate_fr06_metrics(df)
    q = query.lower().strip()

    # 1. Average resolution time
    if any(k in q for k in ["resolution time", "average resolution", "avg resolution", "how long", "hours"]):
        res = metrics["resolution"]
        if res["avg_hours"] is None:
            return (
                "Average completed-issue resolution time is currently unavailable because "
                "no Resolved or Closed issues contain valid numeric resolution times."
            )
        return (
            f"Average Completed-Issue Resolution Time: {res['avg_hours']} hours.\n"
            f"Basis: Calculated from {res['valid_completed_count']} Resolved/Closed issues with valid durations "
            f"(excluding {res['excluded_unresolved_count']} Open/In Progress unresolved issues so blank values do not skew the average)."
        )

    # 2. Most frequent issue category
    if any(k in q for k in ["category", "categories", "frequent", "recurring", "most common"]):
        lines = [
            f"Most Frequent Issue Category: {metrics['top_category']} ({metrics['top_category_count']} issues).",
            "\nFull Category Breakdown:",
        ]
        for _, row in metrics["category_df"].iterrows():
            lines.append(f"- {row['Issue Category']}: {row['Issue Count']} ({row['Share (%)']}%)")
        return "\n".join(lines)

    # 3. Team workload
    if any(k in q for k in ["team", "workload", "department"]):
        lines = [
            f"Team with the Highest Issue Count: {metrics['top_team']} ({metrics['top_team_count']} issues).",
            "Note: This reflects the largest recorded issue workload, not automatically the lowest efficiency.",
            "\nTeam Workload Breakdown:",
        ]
        for _, row in metrics["team_df"].iterrows():
            lines.append(f"- {row['Team']}: {row['Issue Count']} ({row['Share (%)']}%)")
        return "\n".join(lines)

    # 4. Monthly issue counts
    if any(k in q for k in ["month", "monthly", "august", "september", "october", "trend", "change"]):
        monthly_df = metrics["monthly_df"]
        if monthly_df.empty:
            return "Monthly issue counts are unavailable due to missing or invalid reported_at dates."
        lines = ["Monthly Issue Counts:"]
        for _, row in monthly_df.iterrows():
            lines.append(f"- {row['Month Name']} ({row['Month']}): {row['Issue Count']} issues")
        return "\n".join(lines)

    # 5. Region-wise issue counts
    if any(k in q for k in ["region", "regional", "geographic", "north", "south", "east", "west"]):
        lines = [
            f"Region with the Highest Issue Count: {metrics['top_region']} ({metrics['top_region_count']} issues).",
            "\nRegion-Wise Issue Breakdown:",
        ]
        for _, row in metrics["region_df"].iterrows():
            lines.append(f"- {row['Region']}: {row['Issue Count']} ({row['Share (%)']}%)")
        return "\n".join(lines)

    # Fallback: return full FR-06 summary
    return format_fr06_summary(metrics)



# --- FR-07: Question Routing & Unified Handlers ---

SOP_ROUTE_KEYWORDS = [
    "sop",
    "procedure",
    "procedures",
    "escalat",
    "responsible for",
    "responsibility",
    "responsibilities",
    "routing",
    "route",
    "guideline",
    "guidelines",
    "policy",
    "policies",
    "rule",
    "rules",
    "define",
    "definition",
    "definitions",
    "priority guidance",
    "issue priorities",
    "how should",
    "how to handle",
    "what should be followed",
    "call-center",
    "call center",
    "support number",
    "hotline",
    "phone number",
    "contact",
]

DATA_ROUTE_KEYWORDS = [
    "how many",
    "total",
    "count",
    "counts",
    "number of",
    "open",
    "in progress",
    "in-progress",
    "resolved",
    "closed",
    "unresolved",
    "completed",
    "pending",
    "average",
    "avg",
    "resolution time",
    "how long",
    "hours",
    "most frequent",
    "frequently",
    "recurring",
    "highest",
    "workload",
    "category",
    "categories",
    "month",
    "monthly",
    "august",
    "september",
    "october",
    "trend",
    "volume",
    "volumes",
    "region",
    "regional",
    "geographic",
    "north",
    "south",
    "east",
    "west",
    "breakdown",
    "status",
    "statuses",
]

FR06_DATA_KEYWORDS = [
    "resolution time",
    "average",
    "avg",
    "how long",
    "hours",
    "category",
    "categories",
    "frequent",
    "frequently",
    "recurring",
    "most common",
    "team",
    "workload",
    "department",
    "month",
    "monthly",
    "august",
    "september",
    "october",
    "trend",
    "change",
    "region",
    "regional",
    "geographic",
    "north",
    "south",
    "east",
    "west",
]


def classify_question_route(query):
    """Determines whether a question belongs to 'sop' (RAG) or 'data' (pandas)."""
    q = query.lower().strip()

    # Check explicit SOP/procedure signals first (handles questions like
    # "How does the SOP define issue statuses?" or "Which team is responsible for X?")
    if any(keyword in q for keyword in SOP_ROUTE_KEYWORDS):
        return "sop"

    if any(keyword in q for keyword in DATA_ROUTE_KEYWORDS):
        return "data"

    # Default to SOP RAG for general policy/procedural questions
    return "sop"


def answer_data_question(query, df):
    """Routes structured data questions to FR-06 (workload/trends) or FR-05 (volumes/status)."""
    q = query.lower().strip()
    if any(keyword in q for keyword in FR06_DATA_KEYWORDS):
        return answer_workload_and_trend_question(query, df)
    return answer_core_issue_question(query, df)


def route_and_answer_question(query, df, vector_store):
    """Unified FR-07 handler: routes the query and returns (route, answer, sources, feedback)."""
    if not query or not query.strip():
        return (
            "None",
            "",
            "",
            "Please enter an operational data or SOP procedure question.",
        )

    route = classify_question_route(query)

    if route == "data":
        if df is None or df.empty:
            return (
                "Pandas Structured Data Analysis",
                "",
                "",
                "Missing Data File: Please upload and validate operations_issues.csv (or Excel) before asking data metrics questions.",
            )
        answer = answer_data_question(query, df)
        return (
            "Pandas Structured Data Analysis (FR-05 / FR-06)",
            answer,
            "Calculated directly from the validated operational dataset using pandas (no LLM estimation).",
            "Success: Answer calculated using verified pandas data analysis.",
        )

    # Otherwise route == "sop"
    if vector_store is None:
        return (
            "Operations SOP RAG (LangChain + DeepSeek)",
            "",
            "",
            "Missing SOP Document: Please upload and process operations_sop.pdf (or TXT) before asking procedure questions.",
        )

    answer, sources_text = answer_sop_question(query, vector_store)
    if "Error" in answer:
        feedback = "Notice: SOP chunks were retrieved from FAISS, but the LLM call returned an error."
    else:
        feedback = "Success: Answer generated from retrieved Operations SOP excerpts."

    return (
        "Operations SOP RAG (FAISS + LangChain + DeepSeek)",
        answer,
        sources_text,
        feedback,
    )


# --- Placeholders for FR-08 & FR-09 (so the FR-07 UI is complete and ready) ---

# --- FR-08: Fixed-Format Operations Performance Report ---

REPORT_TITLE = "Atlas Operations Performance Report"


def build_business_findings(core_metrics, fr06_metrics):
    """Generates data-backed business findings strictly from pandas metrics."""
    findings = []
    total = core_metrics["total_issues"] or 1

    # 1. Leading category finding
    top_cat = fr06_metrics["top_category"]
    top_cat_cnt = fr06_metrics["top_category_count"]
    cat_share = round((top_cat_cnt / total) * 100, 1)
    findings.append(
        f"<strong>{html.escape(str(top_cat))}</strong> was the most frequent operational issue category, "
        f"accounting for <strong>{top_cat_cnt} of {total} issues ({cat_share}%)</strong>."
    )

    # 2. Unresolved backlog finding
    unresolved = core_metrics["unresolved"]
    unresolved_share = round((unresolved / total) * 100, 1)
    findings.append(
        f"<strong>{unresolved} issues ({unresolved_share}%)</strong> remain unresolved "
        f"({core_metrics['open']} Open and {core_metrics['in_progress']} In Progress) and require active follow-up."
    )

    # 3. Team workload finding (framed neutrally as workload volume)
    top_team = fr06_metrics["top_team"]
    top_team_cnt = fr06_metrics["top_team_count"]
    team_share = round((top_team_cnt / total) * 100, 1)
    findings.append(
        f"<strong>{html.escape(str(top_team))}</strong> handled the largest recorded workload with "
        f"<strong>{top_team_cnt} issues ({team_share}% of total volume)</strong>."
    )

    # 4. Resolution performance finding
    res = fr06_metrics["resolution"]
    if res["avg_hours"] is not None:
        findings.append(
            f"Completed issues (Resolved/Closed) averaged <strong>{res['avg_hours']} hours</strong> to resolve "
            f"across {res['valid_completed_count']} issues with valid duration records "
            f"({res['excluded_unresolved_count']} unresolved issues excluded)."
        )
    else:
        findings.append(
            "Average resolution time for completed issues is currently unavailable due to missing valid durations."
        )

    # 5. Monthly trend & regional distribution finding
    monthly_df = fr06_metrics["monthly_df"]
    if len(monthly_df) >= 2:
        first_row = monthly_df.iloc[0]
        last_row = monthly_df.iloc[-1]
        peak_row = monthly_df.loc[monthly_df["Issue Count"].idxmax()]
        findings.append(
            f"Monthly volume moved from <strong>{first_row['Issue Count']}</strong> in "
            f"{html.escape(str(first_row['Month Name']))} to <strong>{last_row['Issue Count']}</strong> in "
            f"{html.escape(str(last_row['Month Name']))}, peaking in "
            f"<strong>{html.escape(str(peak_row['Month Name']))} ({peak_row['Issue Count']} issues)</strong>."
        )

    top_region = fr06_metrics["top_region"]
    top_region_cnt = fr06_metrics["top_region_count"]
    if top_region != "Unavailable":
        findings.append(
            f"Geographically, the <strong>{html.escape(str(top_region))}</strong> region recorded the highest "
            f"issue volume with <strong>{top_region_cnt} issues</strong>."
        )

    return findings


def render_email_safe_table(df, columns):
    """Converts a small pandas DataFrame into an email-safe HTML table with inline styles."""
    if df is None or df.empty:
        return "<p style='color:#64748b;font-size:13px;'>No data available.</p>"

    header_cells = "".join(
        f"<th style='text-align:left;padding:8px 10px;background-color:#f1f5f9;"
        f"border-bottom:1px solid #cbd5e1;color:#1e293b;font-size:13px;'>{html.escape(str(col))}</th>"
        for col in columns
    )

    body_rows = []
    for _, row in df.iterrows():
        cells = "".join(
            f"<td style='padding:8px 10px;border-bottom:1px solid #e2e8f0;color:#334155;font-size:13px;'>"
            f"{html.escape(str(row[col]))}</td>"
            for col in columns
        )
        body_rows.append(f"<tr>{cells}</tr>")

    return (
        "<table style='width:100%;border-collapse:collapse;margin-top:8px;'>"
        f"<thead><tr>{header_cells}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table>"
    )


def build_operations_html_report(core_metrics, fr06_metrics):
    """Builds the fixed-format, email-client-safe Atlas Operations Performance Report HTML."""
    res = fr06_metrics["resolution"]
    avg_res_display = (
        f"{res['avg_hours']} hours"
        if res["avg_hours"] is not None
        else "Unavailable"
    )
    avg_res_note = (
        f"Based on {res['valid_completed_count']} Resolved/Closed issues "
        f"({res['excluded_unresolved_count']} unresolved excluded)"
        if res["avg_hours"] is not None
        else "No completed issues with valid durations"
    )

    findings = build_business_findings(core_metrics, fr06_metrics)
    findings_html = "".join(
        f"<li style='margin-bottom:8px;line-height:1.5;'>{item}</li>"
        for item in findings
    )

    monthly_table_html = render_email_safe_table(
        fr06_metrics["monthly_df"], ["Month Name", "Issue Count"]
    )
    region_table_html = render_email_safe_table(
        fr06_metrics["region_df"], ["Region", "Issue Count", "Share (%)"]
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{REPORT_TITLE}</title>
  <style>
    .memo-table table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 13px;
      margin-bottom: 18px;
    }}
    .memo-table th {{
      background-color: #f3f4f6;
      color: #111111;
      font-weight: 700;
      text-align: left;
      padding: 7px 10px;
      border: 1px solid #cbd5e1;
    }}
    .memo-table td {{
      padding: 7px 10px;
      border: 1px solid #cbd5e1;
      color: #1f2937;
    }}
    .memo-list li {{
      margin-bottom: 5px;
    }}
  </style>
</head>

<body style="margin:0;padding:24px 12px;background-color:#f3f1ed;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#111111;">

  <div style="max-width:650px;margin:0 auto;background-color:#ffffff;border:1px solid #e2dfd9;padding:34px 38px 28px;font-size:13.5px;line-height:1.55;">

    <!-- Header (No logos, gold accent rule) -->
    <div style="padding-bottom:14px;border-bottom:2px solid #d4a017;margin-bottom:20px;">
      <div style="font-size:13px;font-weight:800;letter-spacing:0.6px;text-transform:uppercase;color:#111111;">
        NORTHSTAR SYSTEMS
      </div>
      <div style="font-size:11px;letter-spacing:0.5px;text-transform:uppercase;color:#4b5563;margin-top:2px;">
        OPS DIGEST &middot; OPERATIONS PERFORMANCE REPORT
      </div>
      <div style="font-size:12px;color:#374151;margin-top:2px;">
        {html.escape(str(core_metrics['reporting_period']))}
      </div>
    </div>

    <!-- Title & Intro -->
    <h1 style="margin:0 0 10px;font-size:24px;font-weight:700;letter-spacing:-0.4px;color:#111111;">
      {REPORT_TITLE}
    </h1>

    <p style="margin:0 0 18px;color:#1f2937;font-size:13.5px;">
      Hey everyone,<br>
      Here's a quick look at how things moved on the ops front this period&mdash;what got cleared, where tickets piled up, and a few patterns worth keeping an eye on.
    </p>

    <!-- Key Metrics -->
    <table role="presentation" style="width:100%;border-collapse:separate;border-spacing:10px 0;margin:0 -10px 16px;">
      <tr>
        <td style="width:33.3%;background-color:#fafafa;border:1px solid #cbd5e1;border-radius:4px;padding:14px 8px;text-align:center;">
          <div style="font-size:26px;font-weight:800;color:#111111;line-height:1.15;">{core_metrics['total_issues']}</div>
          <div style="font-size:10.5px;font-weight:600;text-transform:uppercase;letter-spacing:0.7px;color:#4b5563;margin-top:4px;">Logged</div>
        </td>
        <td style="width:33.3%;background-color:#fafafa;border:1px solid #cbd5e1;border-radius:4px;padding:14px 8px;text-align:center;">
          <div style="font-size:26px;font-weight:800;color:#111111;line-height:1.15;">{core_metrics['completed']}</div>
          <div style="font-size:10.5px;font-weight:600;text-transform:uppercase;letter-spacing:0.7px;color:#4b5563;margin-top:4px;">Wrapped Up</div>
        </td>
        <td style="width:33.3%;background-color:#fafafa;border:1px solid #cbd5e1;border-radius:4px;padding:14px 8px;text-align:center;">
          <div style="font-size:26px;font-weight:800;color:#111111;line-height:1.15;">{core_metrics['unresolved']}</div>
          <div style="font-size:10.5px;font-weight:600;text-transform:uppercase;letter-spacing:0.7px;color:#4b5563;margin-top:4px;">Still Open</div>
        </td>
      </tr>
    </table>

    <!-- Highlights Box -->
    <div style="margin:0 0 14px;padding:12px 16px;background-color:#fafafa;border:1px solid #cbd5e1;border-radius:4px;color:#1f2937;font-size:13px;">
      <div style="margin-bottom:3px;">
        <strong>Average turnaround:</strong> {html.escape(avg_res_display)}
      </div>
      <div style="margin-bottom:3px;">
        <strong>Biggest volume driver:</strong> {html.escape(str(fr06_metrics['top_category']))} ({fr06_metrics['top_category_count']} tickets)
      </div>
      <div>
        <strong>Heaviest workload:</strong> {html.escape(str(fr06_metrics['top_team']))} ({fr06_metrics['top_team_count']} tickets)
      </div>
    </div>

    <!-- Status Bar -->
    <div style="font-size:12.5px;color:#374151;text-align:center;padding:8px 0 14px;border-bottom:1px solid #d1d5db;margin-bottom:18px;">
      Open <strong style="color:#111111;">{core_metrics['open']}</strong> &nbsp;&middot;&nbsp;
      In progress <strong style="color:#111111;">{core_metrics['in_progress']}</strong> &nbsp;&middot;&nbsp;
      Resolved <strong style="color:#111111;">{core_metrics['resolved']}</strong> &nbsp;&middot;&nbsp;
      Closed <strong style="color:#111111;">{core_metrics['closed']}</strong>
    </div>

    <!-- Insights -->
    <h3 style="font-size:12.5px;text-transform:uppercase;letter-spacing:0.6px;margin:0 0 8px;color:#111111;font-weight:800;">
      What Caught Our Eye
    </h3>
    <ul class="memo-list" style="padding-left:18px;margin:0 0 20px;color:#1f2937;font-size:13px;">
      {findings_html}
    </ul>

    <!-- Breakdown -->
    <h3 style="font-size:12.5px;text-transform:uppercase;letter-spacing:0.6px;margin:0 0 8px;color:#111111;font-weight:800;">
      Month-by-Month
    </h3>
    <div class="memo-table">
      {monthly_table_html}
    </div>

    <h3 style="font-size:12.5px;text-transform:uppercase;letter-spacing:0.6px;margin:18px 0 8px;color:#111111;font-weight:800;">
      Regional Split
    </h3>
    <div class="memo-table">
      {region_table_html}
    </div>

    <!-- Closing -->
    <div style="margin-top:20px;font-size:13px;color:#1f2937;">
      <p style="margin:0 0 10px;">
        Reply directly if anything looks off or if you'd like to pull the raw numbers.
      </p>
      <p style="margin:0;">
        Cheers,<br>
        <strong>Operations Analytics Team</strong> | Northstar Systems
      </p>
    </div>

    <!-- Footer -->
    <div style="margin-top:20px;padding-top:10px;border-top:1px solid #e5e7eb;font-size:11px;color:#6b7280;">
      Sent via Atlas Operations Intelligence
    </div>

  </div>
</body>
</html>"""
def generate_operations_report(df):
    """Gradio FR-08 handler: generates the independent HTML report from validated_df_state."""
    if df is None or df.empty:
        return (
            "",
            "",
            "Error: Cannot generate report. Please upload and validate an operational dataset in Tab 1 first.",
        )

    try:
        core_metrics = calculate_core_issue_metrics(df)
        fr06_metrics = calculate_fr06_metrics(df)
        html_report = build_operations_html_report(core_metrics, fr06_metrics)

        # Optionally save a local copy for inspection
        os.makedirs(SAVE_DIR, exist_ok=True)
        report_path = os.path.join(SAVE_DIR, "atlas_operations_performance_report.html")
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(html_report)

        return (
            html_report,
            html_report,
            f"Success: '{REPORT_TITLE}' generated for {core_metrics['reporting_period']} "
            f"({core_metrics['total_issues']} issues). Ready to send via email.",
        )
    except Exception as e:
        return "", "", f"Error generating operations report: {e}"


# --- FR-09: n8n Webhook Integration & Automated Email Delivery ---

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def is_valid_email(email):
    """Checks basic email syntax before sending to n8n."""
    if not email or not isinstance(email, str):
        return False
    return bool(EMAIL_REGEX.match(email.strip()))


def build_email_webhook_payload(recipient_email, html_report, report_title=REPORT_TITLE):
    """Constructs the JSON payload expected by the n8n Webhook node."""
    return {
        "recipient": recipient_email.strip(),
        "report_title": report_title,
        "html_report": html_report,
    }


def send_report_email(recipient_email, html_report):
    """Gradio FR-09 handler: validates inputs, POSTs payload to n8n, and returns feedback."""
    # Guard 1: Empty report check
    if not html_report or not html_report.strip():
        return (
            "Error: Cannot send an empty report. Please click 'Generate Atlas Operations Performance Report' first."
        )

    # Guard 2: Recipient email validation
    if not recipient_email or not recipient_email.strip():
        return "Error: Please enter a recipient email address."
    if not is_valid_email(recipient_email):
        return (
            f"Error: '{recipient_email.strip()}' is not a valid email address. "
            "Email delivery was prevented."
        )

    # Guard 3: Webhook URL configuration check
    webhook_url = os.getenv("N8N_WEBHOOK_URL", "").strip()
    if not webhook_url:
        return (
            "Configuration Error: N8N_WEBHOOK_URL is not set in your .env file. "
            "Add your local n8n webhook URL and restart the app."
        )

    payload = build_email_webhook_payload(recipient_email, html_report, REPORT_TITLE)

    try:
        response = requests.post(webhook_url, json=payload, timeout=20)
    except requests.exceptions.ConnectionError:
        return (
            f"Connection Error: Could not reach n8n at {webhook_url}. "
            "Make sure your local n8n instance is running and the workflow is active."
        )
    except requests.exceptions.Timeout:
        return "Timeout Error: The n8n workflow took too long to respond."
    except Exception as e:
        return f"Request Error: Failed to contact n8n webhook ({e})."

    # Parse feedback returned by n8n's Respond to Webhook node
    try:
        data = response.json()
        workflow_msg = data.get("message") or data.get("status") or str(data)
    except ValueError:
        workflow_msg = response.text.strip() or f"HTTP {response.status_code}"

    if 200 <= response.status_code < 300:
        return (
            f"Success: Operations report sent to {recipient_email.strip()} via n8n. "
            f"(Workflow response: {workflow_msg})"
        )

    return (
        f"Workflow Error (HTTP {response.status_code}): Email was not sent. "
        f"Details: {workflow_msg}"
    )