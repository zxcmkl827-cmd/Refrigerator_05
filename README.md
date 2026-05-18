# Refrigerator_05

## Run App

Install dependencies and start the local web app:

```bash
python -m pip install -r requirements.txt
python app.py
```

Then open:

```text
http://localhost:3000
```

Step 1 includes image upload, preview, OpenRouter image analysis, editable ingredient results, and a JSON handoff for Step 2.

Step 2 uses the confirmed ingredients and temporary preferences to generate recipe recommendations.

The main application server is implemented in Python with Flask. The small browser script in `public/app.js` is client-side UI code for image preview and editable results.

The default image model is:

```env
OPENROUTER_IMAGE_MODEL=google/gemma-4-26b-a4b-it:free
```

The default recipe model is:

```env
OPENROUTER_RECIPE_MODEL=deepseek/deepseek-v4-flash:free
```

If OpenRouter returns a provider rate limit for that free model, set `OPENROUTER_IMAGE_MODEL` in `.env` to another available vision model and restart the server.

`PRD_step2.md` originally specified `deepseek/deepseek-chat-v3.1:free`, but OpenRouter currently returns `No endpoints found` for that model. The app uses the available free DeepSeek model above by default.

## OpenRouter API Key

Keep the real OpenRouter API key in `.env` only:

```env
OPENROUTER_API_KEY=your_openrouter_api_key_here
```

Use `.env.example` as the shareable template. The real `.env` file is intentionally ignored by Git.

Security checklist:

- Do not commit `.env` or paste the API key into source code.
- Do not expose `OPENROUTER_API_KEY` in browser-side JavaScript.
- Use the key only from server-side code, local scripts, or a trusted backend.
- If the key was ever committed or shared, revoke it in OpenRouter and create a new one.
