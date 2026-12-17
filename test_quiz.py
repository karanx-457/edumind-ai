
from services.pdf_processor import extract_text_from_pdf
from services.quiz_generator import generate_quiz

document_text = extract_text_from_pdf("sample.pdf")

print("Generating quiz... Please wait.")

quiz = generate_quiz(
    document_text,
    num_questions=5,
    difficulty="Medium"
)

score = 0

for i, item in enumerate(quiz, start=1):

    print(f"\nQuestion {i}: {item['question']}")

    for letter, option in zip("ABCD", item["options"]):
        print(f"{letter}. {option}")

    while True:
        answer = input("Your answer: ").strip().upper()

        if answer in ["A", "B", "C", "D"]:
            break

        print("Please enter A, B, C or D.")

    if answer == item["correct_answer"]:
        print("Correct!")
        score += 1
    else:
        print("Incorrect!")
        print("Correct answer:", item["correct_answer"])

    print("Explanation:", item["explanation"])

print("\nQuiz Completed!")
print(f"Final Score: {score}/{len(quiz)}")
print(f"Percentage: {score / len(quiz) * 100:.2f}%")
