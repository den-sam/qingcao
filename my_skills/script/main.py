import os

reader = os.path.join(os.path.dirname(__file__), 'reader.py')

text = ""

for page in reader.pages:
    text += page.extract_text()

print(text)