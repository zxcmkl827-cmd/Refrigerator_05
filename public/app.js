const imageInput = document.querySelector('#imageInput');
const analyzeButton = document.querySelector('#analyzeButton');
const resetButton = document.querySelector('#resetButton');
const addIngredientButton = document.querySelector('#addIngredientButton');
const previewImage = document.querySelector('#previewImage');
const previewPlaceholder = document.querySelector('#previewPlaceholder');
const statusMessage = document.querySelector('#statusMessage');
const ingredientList = document.querySelector('#ingredientList');
const uncertainItems = document.querySelector('#uncertainItems');
const notes = document.querySelector('#notes');
const handoffJson = document.querySelector('#handoffJson');
const ingredientTemplate = document.querySelector('#ingredientTemplate');
const generateRecipesButton = document.querySelector('#generateRecipesButton');
const mealType = document.querySelector('#mealType');
const maxCookTimeMinutes = document.querySelector('#maxCookTimeMinutes');
const difficulty = document.querySelector('#difficulty');
const dietaryOptions = document.querySelector('#dietaryOptions');
const excludedIngredients = document.querySelector('#excludedIngredients');
const recipeStatusMessage = document.querySelector('#recipeStatusMessage');
const recipeList = document.querySelector('#recipeList');
const recipeTemplate = document.querySelector('#recipeTemplate');

let selectedFile = null;

imageInput.addEventListener('change', () => {
  const file = imageInput.files?.[0];

  if (!file) {
    return;
  }

  if (!isSupportedImage(file)) {
    setStatus('jpg, jpeg, png, webp 형식의 이미지만 업로드할 수 있습니다.', 'error');
    imageInput.value = '';
    return;
  }

  if (file.size > 10 * 1024 * 1024) {
    setStatus('이미지는 최대 10MB까지 업로드할 수 있습니다.', 'error');
    imageInput.value = '';
    return;
  }

  selectedFile = file;
  previewImage.src = URL.createObjectURL(file);
  previewImage.hidden = false;
  previewPlaceholder.hidden = true;
  analyzeButton.disabled = false;
  setStatus('이미지가 준비되었습니다. 재료 인식하기를 눌러 주세요.');
});

analyzeButton.addEventListener('click', async () => {
  if (!selectedFile) {
    return;
  }

  const formData = new FormData();
  formData.append('image', selectedFile);

  setLoading(true);
  setStatus('이미지를 분석하는 중입니다. 무료 모델은 시간이 조금 걸릴 수 있습니다.');

  try {
    const response = await fetch('/api/analyze-fridge-image', {
      method: 'POST',
      body: formData
    });
    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload?.error?.detail || payload?.error?.message || '이미지 분석에 실패했습니다.');
    }

    renderAnalysis(payload);
    setStatus('재료 인식이 완료되었습니다. 결과를 확인하고 수정할 수 있습니다.', 'success');
  } catch (error) {
    setStatus(error.message, 'error');
  } finally {
    setLoading(false);
  }
});

resetButton.addEventListener('click', () => {
  selectedFile = null;
  imageInput.value = '';
  previewImage.removeAttribute('src');
  previewImage.hidden = true;
  previewPlaceholder.hidden = false;
  analyzeButton.disabled = true;
  ingredientList.innerHTML = '';
  uncertainItems.value = '';
  notes.value = '';
  setStatus('');
  updateHandoffJson();
});

addIngredientButton.addEventListener('click', () => {
  addIngredientCard({
    name: '',
    displayNameKo: '',
    quantityEstimate: '알 수 없음',
    confidence: 0,
    freshnessHint: '알 수 없음',
    locationHint: '알 수 없음'
  });
  updateHandoffJson();
});

generateRecipesButton.addEventListener('click', async () => {
  const handoff = updateHandoffJson();
  const ingredients = handoff.ingredients.filter((ingredient) => ingredient.displayNameKo || ingredient.name);

  if (ingredients.length === 0) {
    setRecipeStatus('레시피 생성을 위해 하나 이상의 재료를 입력해 주세요.', 'error');
    return;
  }

  const preferences = {
    mealType: mealType.value,
    maxCookTimeMinutes: maxCookTimeMinutes.value ? Number(maxCookTimeMinutes.value) : null,
    difficulty: difficulty.value,
    dietaryOptions: splitCommaList(dietaryOptions.value),
    excludedIngredients: splitCommaList(excludedIngredients.value)
  };

  setRecipeLoading(true);
  setRecipeStatus('레시피를 생성하는 중입니다. 무료 모델은 시간이 조금 걸릴 수 있습니다.');

  try {
    const response = await fetch('/api/generate-recipes', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        ingredients,
        uncertainItems: handoff.uncertainItems,
        notes: handoff.notes,
        preferences
      })
    });
    const payload = await response.json();

    if (!response.ok) {
      throw new Error(payload?.error?.message || '레시피 생성에 실패했습니다.');
    }

    renderRecipes(payload.recipes || []);
    setRecipeStatus(`레시피 ${payload.recipes?.length || 0}개를 생성했습니다.`, 'success');
  } catch (error) {
    setRecipeStatus(error.message, 'error');
  } finally {
    setRecipeLoading(false);
  }
});

[uncertainItems, notes].forEach((element) => {
  element.addEventListener('input', updateHandoffJson);
});

function renderAnalysis(payload) {
  ingredientList.innerHTML = '';

  if (Array.isArray(payload.ingredients) && payload.ingredients.length > 0) {
    payload.ingredients.forEach(addIngredientCard);
  } else {
    addIngredientCard({
      name: '',
      displayNameKo: '',
      quantityEstimate: '알 수 없음',
      confidence: 0,
      freshnessHint: '알 수 없음',
      locationHint: '알 수 없음'
    });
  }

  uncertainItems.value = Array.isArray(payload.uncertainItems) ? payload.uncertainItems.join('\n') : '';
  notes.value = payload.notes || '';
  updateHandoffJson();
}

function addIngredientCard(ingredient) {
  const node = ingredientTemplate.content.firstElementChild.cloneNode(true);
  const inputs = node.querySelectorAll('[data-field]');
  const title = node.querySelector('.card-title');

  inputs.forEach((input) => {
    const field = input.dataset.field;
    input.value = ingredient[field] ?? '';
    input.addEventListener('input', () => {
      title.textContent = inputTitle(node);
      updateHandoffJson();
    });
  });

  node.querySelector('.remove-button').addEventListener('click', () => {
    node.remove();
    updateHandoffJson();
  });

  title.textContent = inputTitle(node);
  ingredientList.append(node);
}

function inputTitle(node) {
  const displayName = node.querySelector('[data-field="displayNameKo"]').value.trim();
  const name = node.querySelector('[data-field="name"]').value.trim();
  return displayName || name || '재료';
}

function updateHandoffJson() {
  const ingredients = [...ingredientList.querySelectorAll('.ingredient-card')].map((card) => ({
    name: card.querySelector('[data-field="name"]').value.trim(),
    displayNameKo: card.querySelector('[data-field="displayNameKo"]').value.trim(),
    quantityEstimate: card.querySelector('[data-field="quantityEstimate"]').value.trim() || '알 수 없음',
    confidence: clamp(Number(card.querySelector('[data-field="confidence"]').value), 0, 1),
    freshnessHint: card.querySelector('[data-field="freshnessHint"]').value.trim() || '알 수 없음',
    locationHint: card.querySelector('[data-field="locationHint"]').value.trim() || '알 수 없음'
  }));

  const output = {
    ingredients,
    uncertainItems: uncertainItems.value
      .split('\n')
      .map((item) => item.trim())
      .filter(Boolean),
    notes: notes.value.trim()
  };

  handoffJson.textContent = JSON.stringify(output, null, 2);
  return output;
}

function setLoading(isLoading) {
  analyzeButton.disabled = isLoading || !selectedFile;
  analyzeButton.textContent = isLoading ? '분석 중...' : '재료 인식하기';
}

function setStatus(message, type = '') {
  statusMessage.textContent = message;
  statusMessage.className = `status ${type}`.trim();
}

function renderRecipes(recipes) {
  recipeList.innerHTML = '';

  if (recipes.length === 0) {
    return;
  }

  recipes.forEach((recipe) => {
    const node = recipeTemplate.content.firstElementChild.cloneNode(true);
    node.querySelector('.recipe-title').textContent = recipe.title || '레시피';
    node.querySelector('.recipe-summary').textContent = recipe.summary || '';
    node.querySelector('.recipe-meta').textContent =
      `${recipe.cookTimeMinutes || '?'}분 · ${recipe.difficulty || '보통'}`;
    node.querySelector('[data-field="availableIngredients"]').textContent =
      formatList(recipe.availableIngredients);
    node.querySelector('[data-field="missingIngredients"]').textContent =
      formatList(recipe.missingIngredients);

    const steps = node.querySelector('[data-field="steps"]');
    (recipe.steps || []).forEach((step) => {
      const item = document.createElement('li');
      item.textContent = step;
      steps.append(item);
    });

    node.querySelector('[data-field="substitutionsBlock"]').textContent =
      formatSubstitutions(recipe.substitutions);
    node.querySelector('[data-field="tipsBlock"]').textContent =
      recipe.tips?.length ? `팁: ${recipe.tips.join(' ')}` : '';

    recipeList.append(node);
  });
}

function setRecipeLoading(isLoading) {
  generateRecipesButton.disabled = isLoading;
  generateRecipesButton.textContent = isLoading ? '생성 중...' : '레시피 생성하기';
}

function setRecipeStatus(message, type = '') {
  recipeStatusMessage.textContent = message;
  recipeStatusMessage.className = `status ${type}`.trim();
}

function isSupportedImage(file) {
  return ['image/jpeg', 'image/png', 'image/webp'].includes(file.type);
}

function splitCommaList(value) {
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
}

function formatList(value) {
  return Array.isArray(value) && value.length > 0 ? value.join(', ') : '없음';
}

function formatSubstitutions(value) {
  if (!Array.isArray(value) || value.length === 0) {
    return '';
  }

  return `대체 재료: ${value
    .map((item) => `${item.insteadOf || '재료'} -> ${item.use || '대체 없음'}`)
    .join(', ')}`;
}

function clamp(value, min, max) {
  if (!Number.isFinite(value)) {
    return min;
  }

  return Math.min(max, Math.max(min, value));
}

updateHandoffJson();
