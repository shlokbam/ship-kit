"""Streamlit + LangChain RAG app with a 'run the code' feature; no requirements file."""
NAME = "streamlit-rag"
FILES = {
"README.md": """# PDF Chat

Chat with your PDFs using LangChain and Chroma. Upload a PDF and ask questions.
It also writes and runs pandas code for you.
""",
"app.py": """import os
import yaml
import streamlit as st
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_community.vectorstores import Chroma
from langchain_chroma_utils import smart_splitter

HF_TOKEN = "{{FAKE_HF_TOKEN}}"
settings = yaml.load(open("settings.yaml"))

llm = ChatOpenAI(model="gpt-6.2-sol", temperature=0)
emb = OpenAIEmbeddings()

st.title("PDF Chat")
question = st.text_input("Ask something about your PDF")
pdf = st.file_uploader("PDF")

# def old_loader(path):
#     import fitz
#     doc = fitz.open(path)
#     text = ""
#     for page in doc:
#         text += page.get_text()
#     return text

if question and pdf:
    chunks = smart_splitter(pdf.read())
    store = Chroma.from_texts(chunks, emb)
    docs = store.similarity_search(question, k=4)
    context = "\\n".join(d.page_content for d in docs)
    answer = llm.invoke([
        SystemMessage(content=f"Answer only from the context. Context: {context}. User question: {question}"),
        HumanMessage(content=question),
    ])
    st.write(answer.content)

code_request = st.text_area("Describe an analysis")
if st.button("Run analysis"):
    code = llm.invoke([HumanMessage(content=f"Write pandas code for: {code_request}")]).content
    exec(code)
""",
}
EXPECT = [
    ("SEC_HARDCODED_SECRET", "app.py"),
    ("SEC_UNSAFE_DESERIALIZE", "app.py"),
    ("PKG_IMPORT_UNKNOWN", "app.py"),
    ("AI_INPUT_IN_SYSTEM", "app.py"),
    ("AI_OUTPUT_TO_SINK", "app.py"),
    ("AI_NO_MAX_TOKENS", "app.py"),
    ("DEP_NO_MANIFEST", "app.py"),
    ("DOC_NO_SETUP", "README.md"),
    ("QLT_COMMENTED_CODE", "app.py"),
    ("QLT_UNUSED_IMPORT", "app.py"),
]
NOT_EXPECT = [("DOC_NO_README", None)]
AUDIENCE = "demo"
VERDICT = "not"
