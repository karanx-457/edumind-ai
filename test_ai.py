
from services.llm_service import generate_response

prompt = "Explain Artificial Intelligence in 3 simple sentences."

response = generate_response(prompt)

print("AI Response:")
print(response)


