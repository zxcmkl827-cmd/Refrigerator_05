import base64
import json
import mimetypes
import os
import re
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import RequestEntityTooLarge

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "image/webp"}
DEFAULT_IMAGE_MODEL = "google/gemma-4-26b-a4b-it:free"
DEFAULT_RECIPE_MODEL = "deepseek/deepseek-v4-flash:free"

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__, static_folder=str(PUBLIC_DIR), static_url_path="")
app.config["MAX_CONTENT_LENGTH"] = MAX_IMAGE_BYTES


@app.get("/")
def index():
    return send_from_directory(PUBLIC_DIR, "index.html")


@app.post("/api/analyze-fridge-image")
def analyze_fridge_image_route():
    api_key = get_openrouter_api_key()

    if not api_key:
        return (
            jsonify(
                {
                    "error": {
                        "code": "MISSING_OPENROUTER_API_KEY",
                        "message": "OpenRouter API 키가 설정되어 있지 않습니다.",
                    }
                }
            ),
            500,
        )

    uploaded_file = request.files.get("image")

    if uploaded_file is None:
        return (
            jsonify(
                {
                    "error": {
                        "code": "IMAGE_REQUIRED",
                        "message": "분석할 이미지를 업로드해 주세요.",
                    }
                }
            ),
            400,
        )

    mime_type = uploaded_file.mimetype or mimetypes.guess_type(uploaded_file.filename)[0]

    if mime_type not in ALLOWED_MIME_TYPES:
        return (
            jsonify(
                {
                    "error": {
                        "code": "UNSUPPORTED_IMAGE_TYPE",
                        "message": "jpg, jpeg, png, webp 형식의 이미지만 업로드할 수 있습니다.",
                    }
                }
            ),
            400,
        )

    image_bytes = uploaded_file.read()

    if not looks_like_supported_image(image_bytes, mime_type):
        return (
            jsonify(
                {
                    "error": {
                        "code": "INVALID_IMAGE",
                        "message": "유효한 이미지 파일을 업로드해 주세요.",
                    }
                }
            ),
            400,
        )

    data_url = f"data:{mime_type};base64,{base64.b64encode(image_bytes).decode('ascii')}"
    model = get_image_model()

    try:
        analysis = analyze_fridge_image(data_url, api_key, model)
    except requests.Timeout:
        return image_analysis_error(504)
    except OpenRouterError as error:
        return image_analysis_error(error.status_code)
    except (ValueError, KeyError, TypeError, requests.RequestException):
        return image_analysis_error(500)

    return jsonify({**analysis, "model": model})


@app.post("/api/generate-recipes")
def generate_recipes_route():
    api_key = get_openrouter_api_key()

    if not api_key:
        return (
            jsonify(
                {
                    "error": {
                        "code": "MISSING_OPENROUTER_API_KEY",
                        "message": "OpenRouter API 키가 설정되어 있지 않습니다.",
                    }
                }
            ),
            500,
        )

    request_payload = request.get_json(silent=True) or {}
    ingredients = request_payload.get("ingredients")
    preferences = request_payload.get("preferences") or {}

    if not isinstance(ingredients, list) or not ingredients:
        return (
            jsonify(
                {
                    "error": {
                        "code": "INGREDIENTS_REQUIRED",
                        "message": "레시피 생성을 위해 하나 이상의 재료가 필요합니다.",
                    }
                }
            ),
            400,
        )

    model = get_recipe_model()

    try:
        recipes = generate_recipes(ingredients, preferences, api_key, model)
    except requests.Timeout:
        return recipe_generation_error(504)
    except OpenRouterError as error:
        return recipe_generation_error(error.status_code)
    except (ValueError, KeyError, TypeError, requests.RequestException):
        return recipe_generation_error(500)

    return jsonify({**recipes, "model": model})


@app.errorhandler(RequestEntityTooLarge)
def handle_too_large(_error):
    return (
        jsonify(
            {
                "error": {
                    "code": "IMAGE_TOO_LARGE",
                    "message": "이미지는 최대 10MB까지 업로드할 수 있습니다.",
                }
            }
        ),
        400,
    )


def analyze_fridge_image(data_url, api_key, model):
    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Refrigerator_05",
        },
        json={
            "model": model,
            "temperature": 0.1,
            "max_tokens": 1200,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You identify visible food ingredients in refrigerator photos. "
                        "Return only valid JSON with no markdown fences."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "\n".join(
                                [
                                    "Analyze this refrigerator image and return JSON in this exact shape:",
                                    '{"ingredients":[{"name":"egg","displayNameKo":"달걀","quantityEstimate":"6개","confidence":0.82,"freshnessHint":"정상으로 보임","locationHint":"문쪽 선반"}],"uncertainItems":["흐릿하게 보이는 녹색 채소"],"notes":"일부 재료는 포장 때문에 확신도가 낮음"}',
                                    "Use Korean for displayNameKo, freshnessHint, locationHint, uncertainItems, and notes.",
                                    'If quantity is unknown, use "알 수 없음". Confidence must be a number from 0 to 1.',
                                ]
                            ),
                        },
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                },
            ],
        },
        timeout=30,
    )

    payload = response.json()

    if not response.ok:
        message = payload.get("error", {}).get("message")
        raise OpenRouterError(status_code=response.status_code, public_detail=message)

    content = payload["choices"][0]["message"]["content"]
    parsed = parse_json_from_model_content(content)

    return normalize_analysis(parsed)


def generate_recipes(ingredients, preferences, api_key, model):
    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost",
            "X-Title": "Refrigerator_05",
        },
        json={
            "model": model,
            "temperature": 0.2,
            "max_tokens": 1800,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        "You recommend practical recipes from refrigerator ingredients. "
                        "Return only valid JSON with no markdown fences. Never include excluded ingredients."
                    ),
                },
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "instruction": (
                                "Recommend exactly 3 Korean-friendly recipes that use the available "
                                "ingredients as much as possible. Keep missing ingredients minimal."
                            ),
                            "responseShape": {
                                "recipes": [
                                    {
                                        "title": "달걀 채소 볶음밥",
                                        "summary": "남은 채소와 달걀로 빠르게 만드는 한 그릇 요리",
                                        "availableIngredients": ["달걀", "당근", "대파"],
                                        "missingIngredients": ["밥", "간장"],
                                        "substitutions": [
                                            {"insteadOf": "대파", "use": "양파"}
                                        ],
                                        "cookTimeMinutes": 15,
                                        "difficulty": "쉬움",
                                        "steps": [
                                            "재료를 한입 크기로 손질한다.",
                                            "팬에 기름을 두르고 채소를 볶는다.",
                                            "달걀과 밥을 넣고 간장으로 간한다.",
                                        ],
                                        "tips": ["찬밥을 사용하면 식감이 좋습니다."],
                                    }
                                ]
                            },
                            "ingredients": ingredients,
                            "preferences": normalize_preferences(preferences),
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
        },
        timeout=30,
    )

    payload = response.json()

    if not response.ok:
        message = payload.get("error", {}).get("message")
        raise OpenRouterError(status_code=response.status_code, public_detail=message)

    content = payload["choices"][0]["message"]["content"]
    parsed = parse_json_from_model_content(content)

    return normalize_recipes(parsed)


def parse_json_from_model_content(content):
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", content)

        if not match:
            raise ValueError("Model response did not contain JSON.")

        return json.loads(match.group(0))


def normalize_analysis(parsed):
    ingredients = []

    if isinstance(parsed.get("ingredients"), list):
        for ingredient in parsed["ingredients"]:
            ingredients.append(
                {
                    "name": string_or_empty(ingredient.get("name")),
                    "displayNameKo": string_or_empty(ingredient.get("displayNameKo")),
                    "quantityEstimate": string_or_default(
                        ingredient.get("quantityEstimate"), "알 수 없음"
                    ),
                    "confidence": number_in_range(ingredient.get("confidence"), 0, 1),
                    "freshnessHint": string_or_default(
                        ingredient.get("freshnessHint"), "알 수 없음"
                    ),
                    "locationHint": string_or_default(
                        ingredient.get("locationHint"), "알 수 없음"
                    ),
                }
            )

    uncertain_items = parsed.get("uncertainItems")

    return {
        "ingredients": ingredients,
        "uncertainItems": [str(item) for item in uncertain_items]
        if isinstance(uncertain_items, list)
        else [],
        "notes": string_or_empty(parsed.get("notes")),
    }


def normalize_recipes(parsed):
    if not isinstance(parsed, dict):
        raise ValueError("Recipe response must be an object.")

    recipes = []

    if isinstance(parsed.get("recipes"), list):
        for recipe in parsed["recipes"][:5]:
            if not isinstance(recipe, dict):
                continue

            recipes.append(
                {
                    "title": string_or_default(recipe.get("title"), "이름 없는 레시피"),
                    "summary": string_or_empty(recipe.get("summary")),
                    "availableIngredients": string_list(recipe.get("availableIngredients")),
                    "missingIngredients": string_list(recipe.get("missingIngredients")),
                    "substitutions": normalize_substitutions(recipe.get("substitutions")),
                    "cookTimeMinutes": int(number_in_range(recipe.get("cookTimeMinutes"), 0, 240)),
                    "difficulty": string_or_default(recipe.get("difficulty"), "보통"),
                    "steps": string_list(recipe.get("steps")),
                    "tips": string_list(recipe.get("tips")),
                }
            )

    if not recipes:
        raise ValueError("Recipe response did not contain recipes.")

    return {"recipes": recipes}


def normalize_substitutions(value):
    if not isinstance(value, list):
        return []

    substitutions = []

    for item in value:
        if not isinstance(item, dict):
            continue

        substitutions.append(
            {
                "insteadOf": string_or_empty(item.get("insteadOf")),
                "use": string_or_empty(item.get("use")),
            }
        )

    return substitutions


def normalize_preferences(value):
    if not isinstance(value, dict):
        return {}

    return {
        "mealType": string_or_empty(value.get("mealType")),
        "maxCookTimeMinutes": value.get("maxCookTimeMinutes"),
        "difficulty": string_or_empty(value.get("difficulty")),
        "dietaryOptions": string_list(value.get("dietaryOptions")),
        "excludedIngredients": string_list(value.get("excludedIngredients")),
    }


def image_analysis_error(status_code):
    return (
        jsonify(
            {
                "error": {
                    "code": "IMAGE_ANALYSIS_FAILED",
                    "message": "이미지 분석에 실패했습니다. 잠시 후 다시 시도해 주세요.",
                }
            }
        ),
        status_code,
    )


def recipe_generation_error(status_code):
    return (
        jsonify(
            {
                "error": {
                    "code": "RECIPE_GENERATION_FAILED",
                    "message": "레시피 생성에 실패했습니다. 잠시 후 다시 시도해 주세요.",
                }
            }
        ),
        status_code,
    )


def get_openrouter_api_key():
    api_key = os.getenv("OPENROUTER_API_KEY")

    if api_key:
        return api_key.strip()

    env_path = BASE_DIR / ".env"

    if not env_path.exists():
        return ""

    lines = [
        line.strip()
        for line in env_path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    key_value_lines = []

    for line in lines:
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        normalized_key = key.strip().lstrip("\ufeff")
        key_value_lines.append((normalized_key, value.strip()))

        if normalized_key == "OPENROUTER_API_KEY":
            return strip_quotes(value.strip())

    first_line = lines[0] if lines else ""

    if first_line and "=" not in first_line:
        return strip_quotes(first_line)

    for key, value in key_value_lines:
        if key != "OPENROUTER_IMAGE_MODEL":
            return strip_quotes(value)

    return ""


def get_image_model():
    return os.getenv("OPENROUTER_IMAGE_MODEL", DEFAULT_IMAGE_MODEL).strip() or DEFAULT_IMAGE_MODEL


def get_recipe_model():
    return os.getenv("OPENROUTER_RECIPE_MODEL", DEFAULT_RECIPE_MODEL).strip() or DEFAULT_RECIPE_MODEL


def looks_like_supported_image(image_bytes, mime_type):
    if mime_type == "image/jpeg":
        return image_bytes.startswith(b"\xff\xd8\xff")

    if mime_type == "image/png":
        return image_bytes.startswith(b"\x89PNG\r\n\x1a\n")

    if mime_type == "image/webp":
        return image_bytes.startswith(b"RIFF") and image_bytes[8:12] == b"WEBP"

    return False


def string_or_empty(value):
    return value if isinstance(value, str) else ""


def string_or_default(value, fallback):
    return value if isinstance(value, str) and value.strip() else fallback


def string_list(value):
    if not isinstance(value, list):
        return []

    return [str(item).strip() for item in value if str(item).strip()]


def number_in_range(value, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return minimum

    return min(maximum, max(minimum, number))


def strip_quotes(value):
    return value.strip().strip("\"'")


class OpenRouterError(Exception):
    def __init__(self, status_code, public_detail=None):
        super().__init__(public_detail or "OpenRouter request failed.")
        self.status_code = status_code
        self.public_detail = public_detail


if __name__ == "__main__":
    port = int(os.getenv("PORT", "3000"))
    app.run(host="127.0.0.1", port=port)
