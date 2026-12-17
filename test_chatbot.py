
from services.pdf_processor import extract_text_from_pdf
from services.chatbot import ask_document

document_text = extract_text_from_pdf("sample.pdf")

if not document_text.strip():
    print("No text found in PDF.")
else:
    print("Document loaded successfully!")
    print("Welcome to EduMind AI")
    print("Type 'exit' to stop.")

    while True:

        question = input("\nAsk your question: ")

        if question.lower().strip() == "exit":
            print("Chatbot closed.")
            break

        if not question.strip():
            continue

        answer = ask_document(document_text, question)

        print("\nEduMind AI:")
        print(answer)
