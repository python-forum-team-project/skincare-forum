from json import load
from pathlib import Path
from fastapi import Request


DEFAULT_LANGUAGE = 'en'
SUPPORTED_LANGUAGES = ('en', 'bg', 'de')

LANGUAGES_DIR = Path(__file__).resolve().parent.parent / 'languages'


def load_translations() -> dict:
    translations = {}

    for language in SUPPORTED_LANGUAGES:
        file_path = LANGUAGES_DIR / f'{language}.json'

        with open(file_path, encoding='utf-8') as file:
            translations[language] = load(file)

    return translations


TRANSLATIONS = load_translations()


def get_language(request: Request) -> str:
    language = request.cookies.get('language', DEFAULT_LANGUAGE)

    if language not in SUPPORTED_LANGUAGES:
        return DEFAULT_LANGUAGE

    return language


def get_translations(language: str) -> dict:
    if language not in SUPPORTED_LANGUAGES:
        language = DEFAULT_LANGUAGE

    translations = {}

    for section, values in TRANSLATIONS[DEFAULT_LANGUAGE].items():
        translations[section] = values.copy()
        translations[section].update(
            TRANSLATIONS[language].get(section, {})
        )

    return translations


def translate_message(request: Request, message: str) -> str:
    language = get_language(request)
    translations = get_translations(language)

    return translations.get('messages', {}).get(message, message)


def translation_context(request: Request) -> dict:
    language = get_language(request)

    return {
        'language': language,
        't': get_translations(language)
    }