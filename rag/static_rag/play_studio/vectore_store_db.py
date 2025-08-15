import os
from collections.abc import Mapping
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.document_loaders import UnstructuredMarkdownLoader
from langchain.text_splitter import RecursiveCharacterTextSplitter, CharacterTextSplitter
from langchain.schema import Document
from langchain_community.vectorstores import FAISS

embeddings = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2",
    model_kwargs={"device": "cuda"}  
)

def normalize_doc(doc, remove_metadata=False):
    """Convert loader output into a proper Document, optionally removing metadata."""
    try:
        if isinstance(doc, tuple):
            content = doc[0]
            metadata = {} if remove_metadata else (doc[1] if len(doc) > 1 else {})
            if not remove_metadata and not isinstance(metadata, Mapping):
                metadata = {"info": str(metadata)}
            return Document(page_content=content, metadata=metadata)
        elif isinstance(doc, Document):
            if remove_metadata:
                doc.metadata = {}
            elif not isinstance(doc.metadata, Mapping):
                doc.metadata = {"info": str(doc.metadata)}
            return doc
        else:
            return None
    except Exception as e:
        return None

def apply_text_splitting(docs, strategy="recursive", chunk_size=1000, chunk_overlap=200):
    """Apply different text splitting strategies to documents."""
    if strategy == "recursive":
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            length_function=len,
            separators=["\n\n", "\n", " ", ""]
        )
    elif strategy == "character":
        text_splitter = CharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separator="\n"
        )
    elif strategy == "semantic":
        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=[
                "\n```\n",  
                "\n## ",    
                "\n### ",   
                "\n\n",     
                "\n",       
                " ",         
                ""
            ]
        )
    else:
        return docs
    return text_splitter.split_documents(docs)

def load_documents_from_folder(folder_path, mode="elements", 
                              remove_metadata=True, splitting_strategy="semantic", 
                              chunk_size=800, chunk_overlap=150):
    """Load and process documents from a folder without creating a vector store."""
    print(f"🚀 Loading documents from {folder_path}")
    print(f"📋 Settings: mode={mode}, metadata_removed={remove_metadata}, splitting={splitting_strategy}")
    
    md_files = [os.path.join(folder_path, f) for f in os.listdir(folder_path) if f.endswith(".md")]
    
    if not md_files:
        print(f"❌ No markdown files found in {folder_path}")
        return []

    docs = []
    for md_file in md_files:
        try:
            loader = UnstructuredMarkdownLoader(md_file, mode=mode)
            loaded_docs = loader.load()
            print(f"📄 Loaded {os.path.basename(md_file)}: {len(loaded_docs)} items")
            for item in loaded_docs:
                normalized = normalize_doc(item, remove_metadata=remove_metadata)
                if normalized and normalized.page_content.strip():
                    docs.append(normalized)
        except Exception as e:
            print(f"⚠️ Error loading {md_file}: {e}")

    print(f"📊 Total documents after loading: {len(docs)}")
    if mode != "elements" or splitting_strategy != "none":
        print(f"✂️ Applying {splitting_strategy} text splitting...")
        docs = apply_text_splitting(docs, splitting_strategy, chunk_size, chunk_overlap)
        print(f"📊 Documents after splitting: {len(docs)}")

    valid_docs = []
    for doc in docs:
        if (doc is not None and 
            isinstance(doc, Document) and 
            doc.page_content.strip() and 
            len(doc.page_content.strip()) > 10):
            valid_docs.append(doc)

    print(f"📊 Final valid documents: {len(valid_docs)}")
    return valid_docs

def create_unified_vector_store():
    """Create a single unified FAISS vector store combining all data sources."""
    collections = [
        {
            "path": "../openroad_documentations/",
            "strategy": "semantic",
            "chunk_size": 800
        },
        {
            "path": "../openroad_flow_script_documentations/",
            "strategy": "semantic",
            "chunk_size": 1000
        },
        {
            "path": "../tcl/",
            "strategy": "recursive",
            "chunk_size": 600
        }
    ]
    
    all_docs = []
    for config in collections:
        print(f"\n{'='*60}")
        docs = load_documents_from_folder(
            folder_path=config["path"],
            mode="elements",
            remove_metadata=True,
            splitting_strategy=config["strategy"],
            chunk_size=config.get("chunk_size", 800),
            chunk_overlap=150
        )
        all_docs.extend(docs)
        print(f"{'='*60}\n")
    
    if not all_docs:
        print("❌ No valid documents to create vector store")
        return None

    try:
        # Create in-memory FAISS vector store
        vector_store = FAISS.from_documents(
            documents=all_docs,
            embedding=embeddings
        )
        # Optionally save to disk for persistence
        os.makedirs("./faiss_index", exist_ok=True)
        vector_store.save_local("./faiss_index", index_name="unified_eda")
        print("✅ Unified vector store created successfully and saved to ./faiss_index")
        return vector_store
    except Exception as e:
        print(f"❌ Error creating vector store: {e}")
        return None

if __name__ == "__main__":
    create_unified_vector_store()