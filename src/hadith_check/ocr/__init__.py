"""Reading text from images with classic OCR (Tesseract).

Never use a language model or vision-language model here: it could silently
"correct" a fabricated text into a real hadith. OCR output is only used as a search
query; the reply always shows the source text, not the OCR text.
"""
