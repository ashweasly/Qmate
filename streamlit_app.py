# streamlit_app.py
import streamlit as st
import tempfile
import os
import pathlib
from Functions import analyze_multiple_files, read_text_from_file, send_prompt_to_llm

st.set_page_config(layout="wide")
#st.set_page_config(page_title="Code Analyzer", layout="wide")
#st.title("Query Mate-Google for your scripts — Python / SQL / PySpark/QVD")
# Show Philips logo at the top
st.image("Philips_logo.png", width=250)
 
# Custom title with colored "VerifAI" and smaller subtitle
st.markdown("""
    <h1 style="margin-bottom:0;">
        <span style="color:#0B5ED7;">Query Mate-Google for your scripts </span>
    </h1>
    <h4 style="margin-top:0; font-weight:normal;">
        Python / SQL / PySpark/QVD
    </h4>
    """, unsafe_allow_html=True)
 
st.markdown(
    "Upload files or enter filenames located in the same folder. Optionally add a question to send to the LLM along with the system prompt. "
    "After the initial analysis, you can ask follow-up questions per file."
)

# --- Input mode and files ---
mode = st.radio("Input mode", ["Upload files", "Enter filenames (same folder)"], index=0)

file_list = []
if mode == "Upload files":
    uploaded = st.file_uploader("Upload Python/SQL files", accept_multiple_files=True, type=['py', 'sql', 'txt'])
    if uploaded:
        st.write(f"{len(uploaded)} file(s) uploaded.")
        tmp_dir = tempfile.mkdtemp()
        for up in uploaded:
            tmp_path = os.path.join(tmp_dir, up.name)
            with open(tmp_path, "wb") as f:
                f.write(up.getbuffer())
            file_list.append(tmp_path)
else:
    st.info("Files will be read from the same folder as this app. Enter one filename per line, e.g., my_script.py")
    filenames = st.text_area("Enter filenames (one per line)", height=120)
    if filenames.strip():
        for line in filenames.splitlines():
            line = line.strip()
            if line:
                file_list.append(line)

# Optional initial user question to include with the analysis prompt
user_question = st.text_input("Optional: Ask a question to include with the analysis (applies to all files):", "")

# Helper to sanitize keys for session_state
def _safe_key(s: str) -> str:
    return s.replace(os.sep, "_").replace(":", "_").replace(" ", "_")

# Run analysis
if st.button("Analyze"):
    if not file_list:
        st.warning("No files provided.")
    else:
        with st.spinner("Analyzing files..."):
            question_arg = user_question.strip() or None
            try:
                all_results, dep_graph = analyze_multiple_files(file_list, user_question=question_arg)
            except Exception as e:
                st.error(f"Error running analysis: {e}")
                all_results, dep_graph = {}, None

        if all_results:
            st.success("Analysis complete.")
        else:
            st.info("No analysis results returned.")

        # Display results and follow-up UI per file
        for file_path, result in all_results.items():
            st.markdown("---")
            #st.subheader(f"File: {file_path}")

            # Normalize initial analysis text
            analysis = result.get('analysis')
            if analysis is None:
                initial_text = "No analysis returned."
                st.code(initial_text)
            else:
                # If response object has .content (as in your original code), prefer that
                if hasattr(analysis, "content"):
                    initial_text = str(analysis.content)
                else:
                    initial_text = str(analysis)
                st.markdown("**LLM Analysis Output (raw):**")
                st.code(initial_text)

            # Dependencies & formatted markdown
           # st.markdown("**Dependencies:**")
           # deps = result.get('dependencies', {})
            # st.write({
            #     'tables': list(deps.get('tables', [])),
            #     'imports': list(deps.get('imports', [])),
            #     'files': list(deps.get('files', []))
            # })

            st.markdown("**Formatted Markdown Summary:**")
            st.markdown(result.get('markdown', 'No markdown available.'))

            # --- Follow-up Q&A UI ---
            safe_file_key = _safe_key(str(file_path))
            session_key = f"followup_history_{safe_file_key}"
            input_key = f"followup_input_{safe_file_key}"

            # Initialize history
            if session_key not in st.session_state:
                st.session_state[session_key] = []

            st.markdown("### Ask a follow-up question about this analysis")
            followup_input = st.text_input(f"Follow-up question for {pathlib.Path(file_path).name}", key=input_key)

            col1, col2 = st.columns([1, 1])
            with col1:
                if st.button("Ask follow-up", key=f"ask_followup_btn_{safe_file_key}"):
                    if not followup_input.strip():
                        st.warning("Please enter a follow-up question.")
                    else:
                        prior = initial_text or ""
                        followup_question = followup_input.strip()

                        # Compose a prompt that includes the prior LLM analysis and the follow-up question
                        composed_prompt = (
                            "You are an expert code analyst. Below is the prior analysis you provided:\n\n"
                            f"{prior}\n\n"
                            "User follow-up question:\n\n"
                            f"{followup_question}\n\n"
                            "Please answer the follow-up concisely and reference relevant lines/conditions from the prior analysis if applicable."
                        )

                        try:
                            print("Sending follow-up prompt to LLM:")
                            reply = send_prompt_to_llm(composed_prompt)
                        except Exception as e:
                            st.error(f"Error calling LLM: {e}")
                            reply = None

                        # Normalize reply text
                        if reply is None:
                            reply_text = "No reply (error)."
                        elif hasattr(reply, "content"):
                            reply_text = str(reply.content)
                        else:
                            reply_text = str(reply)
                      ###############################################  
                        # Display the reply immediately
                        st.markdown("**LLM Follow-up Response:**")
                        st.code(reply_text)
                        ###############################################
                        # Append to history
                        st.session_state[session_key].append({
                            "question": followup_question,
                            "answer": reply_text
                        })

                        # Clear the input field
                        st.session_state[input_key] = ""

            with col2:
                if st.button("Clear follow-ups", key=f"clear_followups_{safe_file_key}"):
                    st.session_state[session_key] = []

            # Display follow-up history
            if st.session_state.get(session_key):
                st.markdown("**Follow-up history:**")
                for i, qa in enumerate(st.session_state[session_key], start=1):
                    st.markdown(f"- **Q{i}:** {qa['question']}")
                    st.markdown(f"  - **A{i}:**")
                    st.code(qa['answer'])

# Optionally visualize dependency graph (if available)
try:
    if 'dep_graph' in locals() and dep_graph is not None:
        import networkx as nx
        import matplotlib.pyplot as plt
        st.markdown("---")
        st.markdown("**Dependency Graph:**")
        fig, ax = plt.subplots(figsize=(8, 6))
        nx.draw(dep_graph, with_labels=True, node_size=1200, font_size=8, ax=ax)
        st.pyplot(fig)
except Exception:
    # Silent fallback if plotting fails
    passasdaa