# Language Translation Tool

An interactive Language Translation Tool developed using Python as part of my CodeAlpha internship.

## Overview

The Language Translation Tool is designed to help users translate text between different languages through a simple and accessible application interface.

This project provided an opportunity to explore language translation workflows, user input processing, and the integration of translation functionality into a Python application.

## Features

- Text input for translation.
- Translation between supported languages.
- Simple and interactive user interface.
- User-friendly translation workflow.
- Organized application structure.

## Technologies Used

## Technologies Used

-Python 3: the main programming language
-Translation APIs:
  * Google Cloud Translation API (v2, REST)
  * Microsoft Translator API (v3.0, REST)
  * MyMemory Translation API (free, no key)
  * `deep-translator`: free fallback using the Google Translate web endpoint
-Flask : backend web framework and REST API
-HTML, CSS and JavaScript: the user interface (dark mode, copy, voice input and speech)
-SQLite: translation history and caching
-Web Speech API (browser): text-to-speech and voice input
-Requests: HTTP calls to the translation APIs
-langdetect: language detection for the free engines
-pytest: automated tests

## How It Works

1. The user enters the text they want to translate.
2. The user selects the source and target languages, where supported.
3. The application processes the translation request.
4. The translated text is displayed to the user.

## Project Structure

The repository contains multiple development versions:

- `LanguageTranslationTool/`
- `LanguageTranslationTool_v2/`
- `LanguageTranslationTool_v3/`

Refer to the individual folders for their respective implementations.

## Getting Started

### 1. Clone the repository

```bash
git clone https://github.com/avishekaryan/CodeAlpha_LanguageTranslationTool.git
```

### 2. Navigate to the project

```bash
cd CodeAlpha_LanguageTranslationTool
```

### 3. Install dependencies

Install the dependencies required by your selected version.

```bash
pip install -r requirements.txt
```

If a requirements file is not provided, install the dependencies listed in the selected version's documentation.

### 4. Run the application

Follow the execution instructions provided in the selected version's folder.

## What I Learned

Through this project, I explored:

- Working with language translation functionality.
- Processing user-provided text.
- Integrating external libraries or APIs.
- Building interactive Python applications.
- Handling application workflows and debugging.

## Internship

Developed as part of my **CodeAlpha Internship**, where I gained practical experience by implementing a language translation application.

## Author

**Abhishek Kumar Sah**

GitHub: https://github.com/avishekaryan

---

Feedback and suggestions are welcome!
