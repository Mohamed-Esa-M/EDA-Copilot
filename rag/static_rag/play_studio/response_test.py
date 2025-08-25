import csv
import time
from rag import load_vector_store, query_unified_rag

queries = [
    "Give the query script to get top module of the design",
    "What files are required to perform synthesis",
    "What files are generated after synthesis",
    "Give the basic TCL commands to run synthesis and their script",
    "How do I read/write Verilog and perform synthesis",
    "Give me a sample flow script for synthesis",
    "Write a TCL script to report area, power",
    "Write a TCL script to create multiple clocks",
    "Give the query commands/TCL scripts of SDC",
    "How to get a list of all cells in the loaded design",
    "Provide the entire flow script from RTL to GDSII",
    "What are the optional input files to perform synthesis",
    "Give the TCL script to get the ports",
    "How to run STA in OpenROAD without running the full flow",
    "Generate a script to filter timing paths worse than -0.1 ns",
    "How to check if a specific cell exists in the loaded library",
    "How to print the current technology LEF file name?",
    "How to list all loaded Verilog files",
    "Provide the TCL script to report the cell area by cell type",
    "How to check which netlist is currently using",
    "How to extract timing reports for only one path group",
    "How to change the loaded library to another new library (like reload/ read new lib file)",
    "Generate script to get cells of a particular lib, & all libs",
    "List all the commands used to perfom synthesis",
    "Write a TCL script to list all SDC constraints",
    "Generate a script to check for unconnected or missing ports in the netlist",
    "Generate a script to report placement utilization",
    "Generate a script to check for DRC violations",
    "Generate a script to list all critical paths",
    "Generate a script to identify high-fanout nets",
    "Generate a script to report slack for all paths"
]

OUTPUT_CSV = "openroad_queries_responses.csv"

def main():
    vector_store = load_vector_store()
    if not vector_store:
        print("ERROR: Could not load vector store. Exiting.")
        return

    results = []

    for query in queries:
        print(f"\nProcessing query: {query}")
        start_time = time.time()

        try:
            response = query_unified_rag(vector_store, query)
        except Exception as e:
            response = f"ERROR: {e}"

        end_time = time.time()
        response_time = round(end_time - start_time, 2)

        results.append({
            "query": query,
            "response": response.strip(),
            "response_time": response_time,
            "feedback": ""
        })

    # Write to CSV
    with open(OUTPUT_CSV, mode="w", newline="", encoding="utf-8") as csvfile:
        fieldnames = ["query", "response", "response_time", "feedback"]
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)

        writer.writeheader()
        writer.writerows(results)


if __name__ == "__main__":
    main()
