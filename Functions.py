# utils.py
from dotenv import load_dotenv
import os
from ragtemplate.llmModel import llmChatModel
from tabulate import tabulate  # For tabular output formatting
import requests  # For fetching code from GitHub

load_dotenv()

# Model configuration
model_url = os.getenv("MODEL_URL")
model_config = [
    {
        "modelPlatform": "ITAAP",
        "modeltype": "AzureAI",
        "model": "gpt-4o",
        "modelId": "gpt-4o-itaap",
        "modelUrl": model_url,
        "modelVersion": "2024-08-01-preview",
        "client_id": os.getenv("CLIENT_ID"),
        "client_secret": os.getenv("CLIENT_SECRET"),
    }
]
# Initialize the model
model_id = "gpt-4o-itaap"
llm = llmChatModel(model_id, model_config=model_config).get_model()

def send_prompt_to_llm(prompt):
    """
    Send an arbitrary prompt string to the same LLM instance used by analyze_code.
    Returns the raw LLM response object.

    """
    print("========================================= PROMPT SENT TO LLM =================")
    return llm.invoke(prompt)

def analyze_code(input_code, code_type, file_name=None, user_question=None):
    """
    Analyze the input Python or SQL code to extract logic for KPIs and input fields.

    Args:
        input_code (str): The Python or SQL code to analyze.
        code_type (str): The type of code ('python' or 'sql').
        file_name (str): Optional name of the file being analyzed.
        user_question (str): Optional question from the user to include in the prompt.

    Returns:
        dict: Analysis results including dependencies and lineage information.
    """
    # Base prompt
    prompt = f"""
    You are a support agent , who is an expert in code analysis of python, pyspark and sql code.
    Business users will provide you code snippets and ask questions about certain metrics/kpi ,you need to analyze the code  
     explore and provide the filter condition used in few lines in english so that a business person can understand .Use headings in bold.

     The Order of the answer should be as below:
     1.Short User Question Analysis, say the below condition are met or not met due to which we get the alerts, make sure you display only 11 words max in one line as i use small widow its getting hidden 
     2. Flow chart of the filter conditions used in the Represent them visually as a flowchart.
     3. SQL code snippets for the filter conditions used in the code..
     
     
    Code:
    {input_code}
    """

    # Append the user's question if provided
    if user_question:
        prompt += f"\n\nUser question: {user_question}\n\n\nPlease address this question in your analysis"

    response = llm.invoke(prompt)
    tables_referenced = extract_dependencies(input_code, code_type)
    
    return {
        'analysis': response,
        'dependencies': tables_referenced,
        'file_name': file_name
    }

def extract_dependencies(code, code_type):
    """
    Extract table names and file dependencies from the code.
    
    Args:
        code (str): The source code to analyze.
        code_type (str): Type of code ('python' or 'sql').
        
    Returns:
        dict: Dictionary containing tables and files referenced.
    """
    dependencies = {
        'tables': set(),
        'files': set(),
        'imports': set()
    }
    
    if code_type.lower() == 'sql':
        # Extract table names from SQL queries
        import re
        # Find tables in FROM clauses
        from_tables = re.findall(r'FROM\s+([a-zA-Z_][a-zA-Z0-9_]*)', code, re.IGNORECASE)
        # Find tables in JOIN clauses
        join_tables = re.findall(r'JOIN\s+([a-zA-Z_][a-zA-Z0-9_]*)', code, re.IGNORECASE)
        dependencies['tables'].update(from_tables)
        dependencies['tables'].update(join_tables)
    
    elif code_type.lower() == 'python':
        # Extract Python imports and file operations
        import ast
        try:
            tree = ast.parse(code)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for name in node.names:
                        dependencies['imports'].add(name.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        dependencies['imports'].add(node.module)
                elif isinstance(node, ast.Call):
                    # Look for file operations
                    if isinstance(node.func, ast.Name) and node.func.id in ['open', 'read_csv', 'load']:
                        if len(node.args) > 0 and isinstance(node.args[0], ast.Str):
                            dependencies['files'].add(node.args[0].s)
        except:
            pass  # Skip if code cannot be parsed
            
    return dependencies

def analyze_multiple_files(file_list, user_question=None):
    """
    Analyze multiple files and create a dependency graph.
    
    Args:
        file_list (list): List of file paths to analyze.
        user_question (str): Optional user question to pass to analyze_code.
        
    Returns:
        tuple: (Combined analysis results, Dependency graph)
    """
    import networkx as nx
    from pathlib import Path
    
    # Initialize dependency graph
    dep_graph = nx.DiGraph()
    all_results = {}
    
    # Process each file
    for file_path in file_list:
        try:
            # Read file content
            content = read_text_from_file(file_path)
            if isinstance(content, str) and not content.startswith("Error:"):
                # Determine file type
                file_type = 'sql' if file_path.endswith('.sql') else 'python'
                
                # Analyze the file (pass user_question)
                result = analyze_code(content, file_type, Path(file_path).name, user_question=user_question)
                print(result['analysis'])

                # Convert to Markdown (unchanged)
                markdown_output = f"### Alert: {result.get('alert_name', Path(file_path).stem)}\n\n"
                markdown_output += f"**Description:** {result.get('description', '')}\n\n"
                markdown_output += "**Filter Conditions:**\n" + "\n".join(f"- {c}" for c in result.get('filter_conditions', [])) + "\n\n"
                markdown_output += "**ActionHolder Logic:**\n"
                for logic in result.get('action_holder_logic', []):
                    markdown_output += f"- `{logic['condition']}` → **{logic['action']}**\n"

                all_results[file_path] = {
                    'analysis': result['analysis'],
                    'dependencies': result['dependencies'],
                    'markdown': markdown_output
                }

                # Add node to graph
                dep_graph.add_node(file_path)
                
                # Add edges for dependencies
                for table in result['dependencies']['tables']:
                    dep_graph.add_edge(file_path, f"table:{table}")
                for imp in result['dependencies']['imports']:
                    dep_graph.add_edge(file_path, f"import:{imp}")
                for dep_file in result['dependencies']['files']:
                    dep_graph.add_edge(file_path, f"file:{dep_file}")
        
        except Exception as e:
            print(f"Error processing {file_path}: {str(e)}")
    
    return all_results, dep_graph

def read_text_from_file(filename):
    """
    Reads text from a file in the same folder as this Python script.

    Args:
        filename (str): The name of the file to read.

    Returns:
        str: The content of the file.
    """
    try:
        # Get the absolute path of the file
        file_path = os.path.join(os.path.dirname(__file__), filename)
        
        # Open and read the file
        with open(file_path, 'r', encoding='utf-8') as file:
            return file.read()
    except FileNotFoundError:
        return f"Error: The file '{filename}' was not found."
    except Exception as e:
        return f"Error: An unexpected error occurred: {e}"