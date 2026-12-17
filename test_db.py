
from tempfile import TemporaryDirectory
from pathlib import Path

from database import db


with TemporaryDirectory() as temp_dir:

    db.DB_PATH = Path(temp_dir) / "test.db"

    # Test 1: Database initialization
    db.init_db()
    assert db.DB_PATH.exists()
    print("Database created successfully!")

    # Test 2: Save document
    document_id = db.save_document(
        "test_document.pdf",
        "test_hash_123",
        "Artificial Intelligence helps machines learn."
    )

    assert document_id > 0
    print("Document saved. ID:", document_id)

    # Test 3: Duplicate prevention
    duplicate_id = db.save_document(
        "test_document.pdf",
        "test_hash_123",
        "Artificial Intelligence helps machines learn."
    )

    assert document_id == duplicate_id
    assert len(db.get_documents()) == 1
    print("Duplicate document test passed!")

    # Test 4: Save quiz
    questions = [
        {
            "question": "What does AI stand for?",
            "options": [
                "Artificial Intelligence",
                "Automatic Internet",
                "Advanced Input",
                "Applied Information"
            ],
            "correct_answer": "A",
            "explanation": "AI means Artificial Intelligence."
        }
    ]

    quiz_id = db.save_quiz(
        document_id,
        questions,
        "Easy"
    )

    assert quiz_id > 0
    print("Quiz saved. ID:", quiz_id)

    # Test 5: Update score
    db.update_quiz_score(quiz_id, 1)

    quizzes = db.get_quizzes(document_id)

    assert quizzes[0]["score"] == 1
    assert quizzes[0]["questions"] == questions

    print("Quiz score saved successfully!")

    # Test 6: Save flashcards
    cards = [
        {
            "question": "What is AI?",
            "answer": "Artificial Intelligence."
        }
    ]

    flashcard_id = db.save_flashcards(
        document_id,
        cards
    )

    assert flashcard_id > 0
    print("Flashcards saved. ID:", flashcard_id)

    # Test 7: Retrieve stored data
    documents = db.get_documents()
    flashcards = db.get_flashcards(document_id)

    assert documents[0]["id"] == document_id
    assert flashcards[0]["cards"] == cards

    print("Data retrieval successful!")

    print("\nAll 7 database tests passed!")
