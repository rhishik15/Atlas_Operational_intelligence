import gradio as gr
from backend import (
    generate_operations_report,
    get_core_metrics_overview,
    get_workload_and_trend_overview,
    process_uploaded_dataset,
    process_uploaded_sop,
    route_and_answer_question,
    send_report_email,
)

with gr.Blocks(title="Atlas Operations Intelligence Assistant") as demo:
    gr.Markdown("# Atlas Operations Intelligence Assistant")
    gr.Markdown(
        "Upload operational issue records and internal SOP documents to ask questions, "
        "review verified metrics, generate performance reports, and send them by email."
    )

    # Shared session state across all tabs and milestones
    validated_df_state = gr.State(value=None)
    vector_store_state = gr.State(value=None)
    generated_html_state = gr.State(value="")

    # --- Section 1: File Uploads ---
    with gr.Tab("1. Upload Files & Ask Questions"):
        gr.Markdown("### Step 1: Upload Operational Data & SOP Document")
        with gr.Row():
            with gr.Column():
                csv_input = gr.File(
                    label="Operational Issues File (CSV / Excel)",
                    file_types=[".csv", ".xlsx", ".xls"],
                )
                csv_btn = gr.Button("Upload & Validate Issues Data", variant="primary")
                assessment_output = gr.Textbox(
                    label="Dataset Assessment (FR-01)", lines=6
                )
                validation_output = gr.Textbox(
                    label="Validation Report (FR-02)", lines=5
                )

            with gr.Column():
                sop_input = gr.File(
                    label="Operations SOP Document (PDF / TXT)",
                    file_types=[".pdf", ".txt"],
                )
                sop_btn = gr.Button("Process SOP & Build Vector Store", variant="primary")
                sop_status = gr.Textbox(
                    label="SOP Processing Status (FR-03)", lines=6
                )
                preview_output = gr.Dataframe(
                    label="Validated Issues Preview (First 5 Rows)"
                )

        csv_btn.click(
            fn=process_uploaded_dataset,
            inputs=csv_input,
            outputs=[
                assessment_output,
                validation_output,
                preview_output,
                validated_df_state,
            ],
        )
        sop_btn.click(
            fn=process_uploaded_sop,
            inputs=sop_input,
            outputs=[sop_status, vector_store_state],
        )

        gr.Markdown("---")
        gr.Markdown("### Step 2: Ask an Operational Data or SOP Question (FR-07)")

        question_input = gr.Textbox(
            label="Ask a Question",
            placeholder=(
                "Examples: 'How many issues are unresolved?' | "
                "'What was the average resolution time?' | "
                "'What does the SOP say about escalating Critical-priority issues?'"
            ),
        )
        ask_btn = gr.Button("Ask Atlas Assistant", variant="primary")

        with gr.Row():
            route_output = gr.Textbox(label="Routed Processing Component", interactive=False)
            qa_feedback_output = gr.Textbox(label="Status / Feedback", interactive=False)

        answer_output = gr.Textbox(label="Answer", lines=8)
        sources_output = gr.Textbox(
            label="Supporting Evidence / Retrieved SOP Excerpts", lines=8
        )

        ask_btn.click(
            fn=route_and_answer_question,
            inputs=[question_input, validated_df_state, vector_store_state],
            outputs=[route_output, answer_output, sources_output, qa_feedback_output],
        )
        question_input.submit(
            fn=route_and_answer_question,
            inputs=[question_input, validated_df_state, vector_store_state],
            outputs=[route_output, answer_output, sources_output, qa_feedback_output],
        )

    # --- Section 2: Operational Analytics Tables (FR-05 & FR-06) ---
    with gr.Tab("2. Operational Metrics & Trends"):
        gr.Markdown("### Core Issue Volumes & Status Breakdown (FR-05)")
        calc_core_btn = gr.Button("Calculate Core Issue Metrics")
        core_summary_output = gr.Textbox(label="Core Operational Metrics", lines=7)
        status_table_output = gr.Dataframe(label="Status-Wise Issue Breakdown")

        calc_core_btn.click(
            fn=get_core_metrics_overview,
            inputs=validated_df_state,
            outputs=[core_summary_output, status_table_output],
        )

        gr.Markdown("---")
        gr.Markdown("### Category, Team Workload, Resolution Time & Trends (FR-06)")
        calc_fr06_btn = gr.Button("Run Workload & Performance Analysis")
        fr06_summary_output = gr.Textbox(
            label="Workload & Performance Summary", lines=6
        )

        with gr.Row():
            category_table = gr.Dataframe(label="Issue Category Breakdown")
            team_table = gr.Dataframe(label="Team Workload Breakdown")
        with gr.Row():
            monthly_table = gr.Dataframe(label="Monthly Issue Counts")
            region_table = gr.Dataframe(label="Region-Wise Issue Counts")

        calc_fr06_btn.click(
            fn=get_workload_and_trend_overview,
            inputs=validated_df_state,
            outputs=[
                fr06_summary_output,
                category_table,
                team_table,
                monthly_table,
                region_table,
            ],
        )

    # --- Section 3: Report Generation & Email Delivery (FR-08 & FR-09) ---
    with gr.Tab("3. Performance Report & Email Delivery"):
        gr.Markdown("### Generate Standardized HTML Operations Report (FR-08)")
        generate_report_btn = gr.Button(
            "Generate Atlas Operations Performance Report", variant="primary"
        )
        report_preview = gr.HTML(label="HTML Report Preview")

        gr.Markdown("---")
        gr.Markdown("### Send Report by Email via n8n (FR-09)")
        recipient_email_input = gr.Textbox(
            label="Recipient Email Address",
            placeholder="manager@northstarsystems.com",
        )
        send_email_btn = gr.Button("Send Email", variant="primary")
        action_feedback_output = gr.Textbox(
            label="Report & Email Feedback", lines=3, interactive=False
        )

        generate_report_btn.click(
            fn=generate_operations_report,
            inputs=validated_df_state,
            outputs=[generated_html_state, report_preview, action_feedback_output],
        )
        send_email_btn.click(
            fn=send_report_email,
            inputs=[recipient_email_input, generated_html_state],
            outputs=action_feedback_output,
        )

if __name__ == "__main__":
    demo.launch()