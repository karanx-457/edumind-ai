
from services.pdf_processor import extract_text_from_pdf

text = extract_text_from_pdf("sample.pdf")

if text:
    print("PDF text extracted successfully!")
    print("\nExtracted Text:\n")
    print(text[:1500])
else:
    print("No text found in PDF.")
