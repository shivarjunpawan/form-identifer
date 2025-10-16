# Tax Form Analyzer

A Streamlit application that uses OpenAI API to analyze tax documents and extract form information with page numbers.

## Features

- 📄 PDF text extraction with page numbers
- 🤖 AI-powered form identification using OpenAI API
- 📊 Grid display of forms with descriptions
- 📥 Export results to CSV
- 📈 Summary statistics

## Setup

1. **Install Dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2. **Get OpenAI API Key**
   - Visit [OpenAI Platform](https://platform.openai.com/api-keys)
   - Create a new API key
   - Copy the key for use in the application

3. **Run the Application**
   ```bash
   streamlit run app.py
   ```

## Usage

1. Open the application in your browser (usually `http://localhost:8501`)
2. Enter your OpenAI API key in the sidebar
3. Upload a PDF file containing tax forms
4. Click "Analyze Document"
5. View the results in the grid format
6. Download results as CSV if needed

## How It Works

1. **PDF Processing**: The app extracts text from each page of the uploaded PDF
2. **AI Analysis**: OpenAI API analyzes the text to identify tax forms and their locations
3. **Results Display**: Forms are displayed in an organized grid with:
   - Form name/number
   - Page number where it starts
   - Description
   - Sections (if any)

## Supported Form Types

The AI can identify various tax forms including:
- Form 1040 (Individual Income Tax Return)
- Schedule A (Itemized Deductions)
- Schedule B (Interest and Ordinary Dividends)
- Schedule C (Profit or Loss from Business)
- W-2 forms
- 1099 forms
- And many more...

## Requirements

- Python 3.8+
- OpenAI API key
- PDF files with readable text

## Troubleshooting

- **"Could not extract text from PDF"**: The PDF might be image-based or corrupted. Try using a different PDF file.
- **"No forms identified"**: The document might not contain recognizable tax forms, or the text extraction might have failed.
- **API errors**: Check your OpenAI API key and ensure you have sufficient credits.

## Cost Considerations

- OpenAI API usage is charged per token
- Large documents will use more tokens
- Consider the document size and your API budget before processing
