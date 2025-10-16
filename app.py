import streamlit as st
import PyPDF2
import pdfplumber
import openai
import pandas as pd
import re
from typing import List, Dict, Tuple
import os
from io import BytesIO
try:
    # Optional .env support
    from dotenv import load_dotenv  # type: ignore
    load_dotenv()
except Exception:
    pass

# Configure page
st.set_page_config(
    page_title="Tax Form Analyzer",
    page_icon="📄",
    layout="wide"
)

# Initialize OpenAI client
@st.cache_resource
def init_openai_client(api_key: str):
    """Initialize OpenAI client with API key"""
    return openai.OpenAI(api_key=api_key)

def get_api_key() -> str:
    """Retrieve OpenAI API key from env vars or Streamlit secrets."""
    # Prefer env var for local dev / deployment
    key = os.environ.get("OPENAI_API_KEY")
    if key:
        return key
    # Fallback to Streamlit secrets if configured
    try:
        key = st.secrets.get("OPENAI_API_KEY")
    except Exception:
        key = None
    return key or ""

def ensure_ascii(text: str) -> str:
    """Return ASCII-only version of text (drops non-ASCII like emojis)."""
    if not isinstance(text, str):
        return ""
    try:
        return text.encode('ascii', 'ignore').decode('ascii')
    except Exception:
        # Fallback: remove characters with ord>=128
        return ''.join(ch for ch in text if ord(ch) < 128)

def extract_text_from_pdf(pdf_file) -> List[Tuple[int, str]]:
    """
    Extract text from PDF file with page numbers
    Returns list of tuples (page_number, text)
    """
    pages_text = []
    
    try:
        # Try with pdfplumber first (better for complex layouts)
        with pdfplumber.open(pdf_file) as pdf:
            for page_num, page in enumerate(pdf.pages, 1):
                text = page.extract_text()
                if text:
                    pages_text.append((page_num, text.strip()))
        
        if not pages_text:
            # Fallback to PyPDF2
            pdf_reader = PyPDF2.PdfReader(pdf_file)
            for page_num, page in enumerate(pdf_reader.pages, 1):
                text = page.extract_text()
                if text:
                    pages_text.append((page_num, text.strip()))
    
    except Exception as e:
        st.error(f"Error extracting text from PDF: {str(e)}")
        return []
    
    return pages_text

def normalize_form_name(name: str) -> str:
    if not name:
        return ""
    n = name.strip()
    # Drop duplicate leading label
    lower = n.lower()
    if lower.startswith("form form "):
        n = n[5:]
    # Ensure consistent leading label
    if not (lower.startswith("form ") or lower.startswith("schedule ")):
        # Keep W-8*, 1099*, 104*, etc. without adding extra "Form " if they already have it
        if not re.match(r"^(w-\d+|w-8[a-z\-]*|1099[\-a-z]*|104\d|1041|1098[a-z\-]*|w\s*9)\b", n, re.IGNORECASE):
            n = f"Form {n}" if n else n
    # Collapse multiple spaces
    n = re.sub(r"\s+", " ", n)
    return n.strip()

def analyze_forms_with_openai(client, pages_text: List[Tuple[int, str]]) -> List[Dict]:
    """
    Identify the primary form on each page based on the page header.
    Returns a list of dicts: { page_number, form_name } where form_name may be "" if unknown.
    """
    per_page = []
    
    # Combine all text for analysis
    full_text = "\n\n".join([f"Page {page_num}:\n{text}" for page_num, text in pages_text])
    
    # Split into chunks if text is too long
    max_chunk_size = 15000  # Adjust based on your needs
    chunks = []
    
    if len(full_text) > max_chunk_size:
        # Split by pages
        for page_num, text in pages_text:
            if len(text) > max_chunk_size:
                # Split large pages into smaller chunks
                words = text.split()
                chunk_size = max_chunk_size // 2
                for i in range(0, len(words), chunk_size):
                    chunk_text = " ".join(words[i:i + chunk_size])
                    chunks.append((page_num, chunk_text))
            else:
                chunks.append((page_num, text))
    else:
        chunks = pages_text
    
    # Analyze each chunk (page)
    for page_num, text in chunks:
        try:
            safe_text = ensure_ascii(text)
            prompt = f"""
            From ONLY the PAGE HEADER and TITLE area of the following page text,
            identify the single primary tax form name shown on this page.
            Examples of names: "Form W-9", "W-8IMY", "Form 1041", "W-8BEN-E", "1099-INT", "Schedule A".

            Text to analyze:
            {safe_text}

            Respond with JSON ONLY, no commentary. Return a single JSON object with a single key named "form_name".
            The value must be a string with the detected form name (e.g., "Form W-9").
            If not identifiable, return an empty string for the value.
            """
            
            response = client.chat.completions.create(
                model="gpt-3.5-turbo",
                messages=[
                    {"role": "system", "content": "You are a tax document analyzer. Read only the page header to identify the single primary form on the page. Always respond with valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                max_tokens=1000,
                temperature=0.1
            )
            
            # Parse response
            response_text = response.choices[0].message.content.strip()
            
            # Extract JSON from response
            import json
            try:
                obj = None
                # try direct object
                if response_text.strip().startswith('{'):
                    obj = json.loads(response_text)
                else:
                    # fallback: grab first JSON object
                    json_match = re.search(r'\{[\s\S]*\}', response_text)
                    if json_match:
                        obj = json.loads(json_match.group())
                if isinstance(obj, dict):
                    name = obj.get('form_name', '') if obj else ''
                    name = normalize_form_name(str(name)) if name else ''
                    per_page.append({
                        'page_number': page_num,
                        'form_name': name
                    })
                else:
                    per_page.append({ 'page_number': page_num, 'form_name': '' })
            except Exception:
                st.warning(f"Could not parse JSON response for page {page_num}")
                per_page.append({ 'page_number': page_num, 'form_name': '' })
            
        except Exception as e:
            st.error(f"Error analyzing page {page_num}: {str(e)}")
    
    return per_page

def aggregate_form_ranges(per_page_forms: List[Dict]) -> List[Dict]:
    """
    Walk pages in order and build stretches:
    - If the page header shows the same form as the previous non-empty form, extend the range
    - If header shows a new form, start a new range
    - If header is empty, treat as continuation of the current range (if any)
    Returns list of { form_name, start_page, end_page }
    """
    if not per_page_forms:
        return []

    # sort by page_number
    per_page_sorted = sorted(per_page_forms, key=lambda x: int(x.get('page_number', 0)))
    results = []
    current_name = ''
    current_start = None
    current_end = None

    def flush():
        if current_name and current_start is not None:
            results.append({
                'form_name': current_name,
                'start_page': current_start,
                'end_page': current_end
            })

    for item in per_page_sorted:
        page = int(item.get('page_number', 0))
        name_raw = item.get('form_name', '')
        name = normalize_form_name(name_raw) if name_raw else ''

        if not current_name:
            # starting fresh: if no name yet and this page has name, start; if empty, skip until we see a name
            if name:
                current_name = name
                current_start = page
                current_end = page
            continue

        # have current range
        if name:
            if name.lower() == current_name.lower():
                # same form -> extend
                if current_end is None or page == current_end + 1:
                    current_end = page
                else:
                    # gap but same header later: still treat as continuation
                    current_end = page
            else:
                # different header -> flush and start new
                flush()
                current_name = name
                current_start = page
                current_end = page
        else:
            # empty header -> continuation if any
            if current_end is None or page >= current_end:
                current_end = page

    # flush last
    flush()
    return results

def main():
    st.title("📄 Tax Form Analyzer")
    st.markdown("Upload a tax document PDF and get an organized view of all forms with their page locations.")
    
    # Configure API key (no UI entry)
    api_key = get_api_key()
    if api_key:
        try:
            client = init_openai_client(api_key)
        except Exception as e:
            st.error(f"❌ OpenAI client init failed: {str(e)}")
            client = None
    else:
        client = None
    
    # Main content area
    col1, col2 = st.columns([2, 1])
    
    with col1:
        st.header("Upload Document")
        uploaded_file = st.file_uploader(
            "Choose a PDF file",
            type="pdf",
            help="Upload your tax document PDF file"
        )
    
    with col2:
        st.empty()
    
    if uploaded_file and client:
        if st.button("🔍 Analyze Document", type="primary"):
            with st.spinner("Extracting text from PDF..."):
                pages_text = extract_text_from_pdf(uploaded_file)
            
            if not pages_text:
                st.error("❌ Could not extract text from the PDF. Please try a different file.")
                return
            
            st.success(f"✅ Extracted text from {len(pages_text)} pages")
            
            with st.spinner("Analyzing document with AI..."):
                per_page_forms = analyze_forms_with_openai(client, pages_text)
                forms = aggregate_form_ranges(per_page_forms)
            
            if forms:
                st.success(f"✅ Found {len(forms)} forms")
                
                # Display results
                st.header("📋 Form Analysis Results")
                
                # Concise list like: Form W-9: page 1 to 6
                st.subheader("Overview")
                for f in forms:
                    display_name = f.get('form_name', '').strip()
                    lower = display_name.lower()
                    if not (lower.startswith("form ") or lower.startswith("schedule ")):
                        display_name = f"Form {display_name}" if display_name else "Form"
                    st.write(f"**{display_name}**: page {f['start_page']} to {f['end_page']}")
                
                # Download results as CSV
                df = pd.DataFrame(forms)
                csv = df.to_csv(index=False)
                st.download_button(
                    label="📥 Download Results as CSV",
                    data=csv,
                    file_name="tax_forms_analysis.csv",
                    mime="text/csv"
                )
                
                # Summary statistics
                st.header("📊 Summary")
                col1, col2, col3 = st.columns(3)
                
                with col1:
                    st.metric("Total Forms", len(forms))
                
                with col2:
                    unique_forms = len(set(form['form_name'] for form in forms))
                    st.metric("Unique Forms", unique_forms)
                
                with col3:
                    total_pages = len(pages_text)
                    st.metric("Total Pages", total_pages)
                
            else:
                st.warning("⚠️ No tax forms were identified in the document.")
                st.info("💡 Try uploading a different document or check if the PDF contains readable text.")
    
    elif uploaded_file and not client:
        st.warning("⚠️ Missing API key. Set OPENAI_API_KEY or st.secrets before analyzing.")
    
    else:
        st.info("👆 Please upload a PDF file to get started.")

if __name__ == "__main__":
    main()
