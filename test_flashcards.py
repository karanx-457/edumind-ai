
from services.pdf_processor import extract_text_from_pdf
from services.flashcard_generator import generate_flashcards

document_text = extract_text_from_pdf("sample.pdf")

print("Generating flashcards... Please wait.")

flashcards = generate_flashcards(
    document_text,
    num_cards=10
)

known = 0
review = []

print("\nWelcome to EduMind AI Flashcards!")

for i, card in enumerate(flashcards, start=1):

    print("\n" + "=" * 40)
    print(f"Flashcard {i}/{len(flashcards)}")

    print("\nQuestion:", card["question"])

    input("\nPress Enter to reveal answer...")

    print("\nAnswer:", card["answer"])

    while True:
        choice = input(
            "\nDid you know the answer? (y/n): "
        ).strip().lower()

        if choice in ["y", "n"]:
            break

        print("Please enter y or n.")

    if choice == "y":
        known += 1
    else:
        review.append(card)

print("\n" + "=" * 40)
print("Flashcard Revision Completed!")

print(f"Total cards: {len(flashcards)}")
print(f"Mastered: {known}")
print(f"Need revision: {len(review)}")

print(f"Mastery: {known / len(flashcards) * 100:.2f}%")

if review:
    print("\nTopics to revise:")

    for card in review:
        print("-", card["question"])
