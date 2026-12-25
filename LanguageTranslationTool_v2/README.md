# Language Translation Tool (CodeAlpha AI Internship - Task 1)

Desktop app (Tkinter) that translates text between 100+ languages.

## Features
- Source and target language selection, **auto-detect** source
- Swap languages, copy result, paste, clear
- **Text-to-speech** (gTTS) for supported languages
- Translation **history** saved to `history.json`
- Live character counter and input validation
- Runs translation in a background thread (UI never freezes)
- Automatic fallback from Google Translate to MyMemory if one fails
- Unit tests for the core logic

## Run
    pip install -r requirements.txt
    python app.py
    pytest
Internet connection required.

## How it works
`app.py` = GUI, `translator_core.py` = translation, history and speech logic.
Translation uses the `deep-translator` library (Google Translate web endpoint + MyMemory).
