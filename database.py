import sqlite3

def get_db():
    conn = sqlite3.connect('gfs_recipes.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_database():
    conn = get_db()
    c = conn.cursor()
    
    c.executescript('''
        CREATE TABLE IF NOT EXISTS ingredients (
            ingredient_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            gfs_number TEXT UNIQUE,
            unit TEXT,
            case_size REAL DEFAULT 1.0,
            case_unit TEXT,
            brand TEXT
        );

        CREATE TABLE IF NOT EXISTS recipes (
            recipe_id INTEGER PRIMARY KEY,
            name TEXT UNIQUE NOT NULL,
            batch_size REAL DEFAULT 1.0,
            yield_amount TEXT,
            prep_method TEXT
        );

        CREATE TABLE IF NOT EXISTS recipe_ingredients (
            recipe_id INTEGER,
            ingredient_id INTEGER,
            quantity REAL,
            unit TEXT,
            original_text TEXT,
            gfs_number TEXT,
            PRIMARY KEY (recipe_id, ingredient_id)
        );
    ''')
    conn.commit()
    conn.close()
    print("✅ Database ready")