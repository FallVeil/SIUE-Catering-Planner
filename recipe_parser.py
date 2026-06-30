# recipe_parser.py - Clean restart version
import re
from database import get_db
import os
from typing import List

try:
    from docx import Document
    DOCX_AVAILABLE = True
except ImportError:
    DOCX_AVAILABLE = False

try:
    import anthropic
    from pydantic import BaseModel

    AI_PARSING_AVAILABLE = True

    class AIIngredient(BaseModel):
        quantity: float
        unit: str
        name: str
        original_text: str

    class AIRecipe(BaseModel):
        name: str
        batch_size: float
        yield_amount: str
        prep_method: str
        ingredients: List[AIIngredient]

except ImportError:
    AI_PARSING_AVAILABLE = False

def clean_text(text: str) -> str:
    text = text.replace('l ', '1 ').replace(' l', ' 1').replace('O ', '0 ')
    return text.strip()

def extract_text_from_docx(docx_path: str) -> str:
    if not DOCX_AVAILABLE:
        return ""
    try:
        doc = Document(docx_path)
        full_text = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
                if cells:
                    full_text.append(" | ".join(cells))
        return "\n".join(full_text)
    except:
        return ""

def parse_meez_recipe(text: str, filename: str):
    text = clean_text(text)
    lines = [line.strip() for line in text.splitlines() if line.strip()]

    name = _filename_to_recipe_name(filename)

    recipe = {'name': name, 'batch_size': 1.0, 'yield': '', 'prep_method': '', 'ingredients': []}
    state = "ingredients"

    for line in lines:
        lower = line.lower()

        if "total yield" in lower:
            recipe['yield'] = line
            m = re.search(r'(\d+[./]?\d*)', line)
            if m:
                try:
                    recipe['batch_size'] = float(eval(m.group(1)))
                except:
                    pass
            continue

        if any(k in lower for k in ["prep method", "preparation", "direction", "instruction"]):
            state = "prep"
            continue

        if state == "prep":
            if line and not lower.startswith(("meez", "note", "tip", "total yield")):
                recipe['prep_method'] += line + "\n"
            continue

        # Ingredient line
        if re.search(r'^\d|\.?\d', line) or ' | ' in line:
            if ' | ' in line:
                parts = [p.strip() for p in line.split('|')]
                qty_unit = parts[0] if parts else line
                ing_name = ' '.join(parts[1:]) if len(parts) > 1 else line
            else:
                qty_unit = line
                ing_name = line

            qty_str = "1"
            unit = ""
            match = re.match(r'^([\d\s/¼½¾⅓⅔.]+)\s*([a-zA-Z.%]+)?\s*(.+)?$', qty_unit, re.I)
            if match:
                qty_str, unit, rest = match.groups()
                unit = (unit or '').strip()
                if rest:
                    ing_name = rest.strip()

            try:
                qty = eval(qty_str.replace(' ', '+')) if '/' in qty_str else float(qty_str)
            except:
                qty = 1.0

            if ing_name and len(ing_name) > 3:
                recipe['ingredients'].append({
                    'quantity': qty,
                    'unit': unit,
                    'name': ing_name,
                    'original': line
                })

    recipe['prep_method'] = recipe['prep_method'].strip()
    return recipe

def _filename_to_recipe_name(filename: str) -> str:
    name = os.path.splitext(os.path.basename(filename))[0]
    name = re.sub(r'_2026-\d{2}-\d{2}', '', name)
    name = re.sub(r'^Recipe_', '', name)
    return name.replace('_', ' ').strip()

def parse_recipe_with_ai(text: str, filename: str) -> dict:
    """Use Claude to interpret a Meez recipe export, replacing the brittle
    regex parser for documents with inconsistent formatting."""
    client = anthropic.Anthropic()
    fallback_name = _filename_to_recipe_name(filename)

    prompt = f"""Extract structured data from this catering recipe export. The
source formatting is inconsistent (tables flattened to "|"-separated lines,
stray OCR artifacts, irregular spacing), so use your judgement to interpret it
correctly rather than relying on strict patterns.

Recipe filename (use only as a fallback if no clear title appears in the text): {fallback_name}

Recipe text:
\"\"\"
{text}
\"\"\"

Extract:
- name: the recipe's title
- batch_size: the numeric batch yield count (e.g. from a "Total yield" line); use 1.0 if not stated
- yield_amount: the full yield text as written (e.g. "Total yield: 4 gal")
- prep_method: the preparation/instructions steps, cleaned up into readable text
- ingredients: every ingredient line, each with quantity (numeric, convert fractions like 1/2 to 0.5), unit (e.g. "cup", "lb", "ea"), name (the ingredient name only, no quantity/unit), and original_text (the original line as written)"""

    response = client.messages.parse(
        model="claude-opus-4-8",
        max_tokens=8000,
        output_format=AIRecipe,
        messages=[{"role": "user", "content": prompt}],
    )

    parsed = response.parsed_output
    if parsed is None:
        raise ValueError("AI parser returned no structured output")

    return {
        'name': parsed.name.strip() or fallback_name,
        'batch_size': parsed.batch_size,
        'yield': parsed.yield_amount,
        'prep_method': parsed.prep_method,
        'ingredients': [
            {'quantity': ing.quantity, 'unit': ing.unit, 'name': ing.name, 'original': ing.original_text}
            for ing in parsed.ingredients
        ],
    }

def import_recipes_from_docx(docx_path: str):
    text = extract_text_from_docx(docx_path)
    if not text:
        return []

    recipe = None
    if AI_PARSING_AVAILABLE:
        try:
            recipe = parse_recipe_with_ai(text, docx_path)
        except Exception as e:
            print(f"   ⚠️  AI parsing failed for {docx_path} ({e}), falling back to regex parser")

    if recipe is None:
        recipe = parse_meez_recipe(text, docx_path)

    conn = get_db()
    c = conn.cursor()

    clean_name = recipe['name'].strip()
    c.execute('''INSERT OR REPLACE INTO recipes (name, batch_size, yield_amount, prep_method) 
                 VALUES (?,?,?,?)''', (clean_name, recipe['batch_size'], recipe['yield'], recipe['prep_method']))

    c.execute("SELECT recipe_id FROM recipes WHERE name=?", (clean_name,))
    recipe_id = c.fetchone()['recipe_id']

    for ing in recipe['ingredients']:
        # Link only to existing GFS ingredients
        c.execute("SELECT ingredient_id, gfs_number FROM ingredients WHERE name LIKE ?", (f"%{ing['name']}%",))
        row = c.fetchone()
        ing_id = row['ingredient_id'] if row else None
        gfs_num = row['gfs_number'] if row else None

        if ing_id:
            c.execute('''INSERT OR REPLACE INTO recipe_ingredients 
                         (recipe_id, ingredient_id, quantity, unit, original_text, gfs_number) 
                         VALUES (?,?,?,?,?,?)''',
                      (recipe_id, ing_id, ing['quantity'], ing['unit'], ing['original'], gfs_num))

    conn.commit()
    conn.close()
    return [clean_name]