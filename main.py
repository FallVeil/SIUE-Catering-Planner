from database import init_database, get_db
import customtkinter as ctk
from tkinter import messagebox, ttk
import pandas as pd
import os
import re
from recipe_parser import import_recipes_from_docx
from datetime import datetime

ctk.set_appearance_mode("dark")

class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("GFS Recipe & Ordering System")
        self.geometry("1480x880")
       
        init_database()
        self.ensure_folders()
       
        ctk.CTkLabel(self, text="GFS Recipe & Ordering System",
                     font=ctk.CTkFont(size=28, weight="bold")).pack(pady=15)
       
        self.tabview = ctk.CTkTabview(self)
        self.tabview.pack(fill="both", expand=True, padx=20, pady=10)
       
        self.tabview.add("View Ingredients")
        self.tabview.add("View Recipes")
        self.tabview.add("Generate Order")
       
        self.build_view_ingredients_tab()
        self.build_view_recipes_tab()
        self.build_order_tab()
       
        self.after(800, self.run_auto_imports)

    def ensure_folders(self):
        for folder in ["order_guides", "orders", "recipe"]:
            if not os.path.exists(folder):
                os.makedirs(folder)
                print(f"Created folder: {folder}")

    def run_auto_imports(self):
        self.auto_import_order_guides()
        self.auto_import_recipes_from_docx()
        self.refresh_ingredients()
        self.refresh_recipes()

    # ====================== ORDER GUIDES (multi-file) ======================
    def auto_import_order_guides(self):
        folder = "order_guides"
        csv_files = [f for f in os.listdir(folder) if f.lower().endswith('.csv')]
        if not csv_files:
            return
        print(f"Importing {len(csv_files)} order guide(s)...")
        all_data = []
        for f in csv_files:
            try:
                all_data.append(pd.read_csv(os.path.join(folder, f)))
            except:
                pass
        if all_data:
            combined = pd.concat(all_data, ignore_index=True)
            df_clean = pd.DataFrame()
            mappings = {'name': ['item description'], 'gfs_number': ['item number'],
                        'unit': ['unit size'], 'case_size': ['pack size'],
                        'case_unit': ['pack uom'], 'brand': ['brand']}
            for target, keywords in mappings.items():
                for col in combined.columns:
                    if any(k in str(col).lower() for k in keywords):
                        df_clean[target] = combined[col]
                        break
            df_clean = df_clean.dropna(subset=['gfs_number', 'name']).drop_duplicates(subset=['gfs_number'])
            df_clean['case_size'] = pd.to_numeric(df_clean['case_size'], errors='coerce').fillna(1.0)
           
            conn = get_db()
            c = conn.cursor()
            for _, row in df_clean.iterrows():
                c.execute('''INSERT OR REPLACE INTO ingredients
                             (name, gfs_number, unit, case_size, case_unit, brand)
                             VALUES (?,?,?,?,?,?)''',
                          (str(row.get('name','')).strip(),
                           str(row.get('gfs_number','')).strip(),
                           str(row.get('unit','')),
                           float(row.get('case_size',1)),
                           str(row.get('case_unit','')),
                           str(row.get('brand',''))))
            conn.commit()
            conn.close()
            print("✅ Ingredients imported from GFS order guide(s)")

    # ====================== AUTO IMPORT MEEZ DOCX ======================
    def auto_import_recipes_from_docx(self):
        folder = "recipe"
        docx_files = [f for f in os.listdir(folder) if f.lower().endswith('.docx')]
        if not docx_files:
            print("📂 No .docx files found in recipe/ folder")
            return

        print(f"Found {len(docx_files)} Meez .docx file(s)")

        all_imported = []
        for docx in docx_files:
            docx_path = os.path.join(folder, docx)
            file_mtime = os.path.getmtime(docx_path)

            if hasattr(self, 'last_import_times') and docx in self.last_import_times:
                if file_mtime <= self.last_import_times[docx]:
                    continue

            print(f"   🔄 Processing {docx}...")
            try:
                names = import_recipes_from_docx(docx_path)
                all_imported.extend(names)
                if not hasattr(self, 'last_import_times'):
                    self.last_import_times = {}
                self.last_import_times[docx] = file_mtime
            except Exception as e:
                print(f"   ❌ Failed {docx}: {e}")

        if all_imported:
            print(f"✅ Total recipes imported/updated: {len(all_imported)}")

    # ====================== VIEW INGREDIENTS (GFS ONLY) ======================
    def build_view_ingredients_tab(self):
        tab = self.tabview.tab("View Ingredients")
        ctk.CTkLabel(tab, text="All Ingredients (GFS Master List)", font=ctk.CTkFont(size=24, weight="bold")).pack(pady=10)
       
        search_frame = ctk.CTkFrame(tab)
        search_frame.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(search_frame, text="Search:").pack(side="left", padx=5)
        self.ing_search = ctk.CTkEntry(search_frame, placeholder_text="Name or GFS #")
        self.ing_search.pack(side="left", fill="x", expand=True, padx=5)
        self.ing_search.bind("<KeyRelease>", self.filter_ingredients)
       
        columns = ("GFS #", "Name", "Unit", "Case Size", "Case UOM", "Brand")
        self.ing_tree = ttk.Treeview(tab, columns=columns, show="headings", height=28)
        for col in columns:
            self.ing_tree.heading(col, text=col)
            self.ing_tree.column(col, width=450 if col == "Name" else 140)
       
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=self.ing_tree.yview)
        self.ing_tree.configure(yscrollcommand=scrollbar.set)
        self.ing_tree.pack(fill="both", expand=True, padx=20, pady=10)
        scrollbar.pack(side="right", fill="y")
        self.refresh_ingredients()

    def refresh_ingredients(self):
        for item in self.ing_tree.get_children():
            self.ing_tree.delete(item)
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT gfs_number, name, unit, case_size, case_unit, brand FROM ingredients ORDER BY name")
        for row in c.fetchall():
            self.ing_tree.insert("", "end", values=tuple(row))
        conn.close()

    def filter_ingredients(self, event=None):
        text = self.ing_search.get().strip()
        for item in self.ing_tree.get_children():
            self.ing_tree.delete(item)
        conn = get_db()
        c = conn.cursor()
        c.execute("""SELECT gfs_number, name, unit, case_size, case_unit, brand
                     FROM ingredients
                     WHERE name LIKE ? OR gfs_number LIKE ?
                     ORDER BY name""", (f"%{text}%", f"%{text}%"))
        for row in c.fetchall():
            self.ing_tree.insert("", "end", values=tuple(row))
        conn.close()

    # ====================== VIEW RECIPES ======================
    def build_view_recipes_tab(self):
        tab = self.tabview.tab("View Recipes")
        ctk.CTkLabel(tab, text="All Recipes", font=ctk.CTkFont(size=24, weight="bold")).pack(pady=10)
       
        search_frame = ctk.CTkFrame(tab)
        search_frame.pack(fill="x", padx=20, pady=5)
        ctk.CTkLabel(search_frame, text="Search:").pack(side="left", padx=5)
        self.rec_search = ctk.CTkEntry(search_frame, placeholder_text="Recipe name")
        self.rec_search.pack(side="left", fill="x", expand=True, padx=5)
        self.rec_search.bind("<KeyRelease>", self.filter_recipes)
       
        self.rec_tree = ttk.Treeview(tab, columns=("Recipe Name",), show="headings", height=28)
        self.rec_tree.heading("Recipe Name", text="Recipe Name")
        self.rec_tree.column("Recipe Name", width=1200)
        self.rec_tree.bind("<Double-1>", self.show_recipe_detail)
       
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=self.rec_tree.yview)
        self.rec_tree.configure(yscrollcommand=scrollbar.set)
        self.rec_tree.pack(fill="both", expand=True, padx=20, pady=10)
        scrollbar.pack(side="right", fill="y")
       
        btn_frame = ctk.CTkFrame(tab)
        btn_frame.pack(fill="x", padx=20, pady=8)
        ctk.CTkButton(btn_frame, text="Refresh List", command=self.refresh_recipes).pack(side="left", padx=5)
        
        self.refresh_recipes()

    def refresh_recipes(self):
        for item in self.rec_tree.get_children():
            self.rec_tree.delete(item)
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name FROM recipes ORDER BY name")
        for row in c.fetchall():
            self.rec_tree.insert("", "end", values=(row[0],))
        conn.close()

    def filter_recipes(self, event=None):
        text = self.rec_search.get().strip()
        for item in self.rec_tree.get_children():
            self.rec_tree.delete(item)
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name FROM recipes WHERE name LIKE ? ORDER BY name", (f"%{text}%",))
        for row in c.fetchall():
            self.rec_tree.insert("", "end", values=(row[0],))
        conn.close()

    # ====================== RECIPE DETAIL + SUB-RECIPE SUPPORT ======================
    def show_recipe_detail(self, event=None):
        selected = self.rec_tree.selection()
        if not selected:
            return
        recipe_name = self.rec_tree.item(selected[0])['values'][0]
        self.show_recipe_detail_by_name(recipe_name)

    def show_recipe_detail_by_name(self, recipe_name):
        detail_win = ctk.CTkToplevel(self)
        detail_win.title(f"Recipe: {recipe_name}")
        detail_win.geometry("1300x800")

        ctk.CTkLabel(detail_win, text=recipe_name, 
                     font=ctk.CTkFont(size=26, weight="bold")).pack(pady=10)

        ctk.CTkLabel(detail_win, text="Ingredients", font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=20)
        
        columns = ("Qty", "Unit", "Ingredient", "GFS #")
        tree = ttk.Treeview(detail_win, columns=columns, show="headings", height=20)
        tree.heading("Qty", text="Quantity")
        tree.heading("Unit", text="Unit")
        tree.heading("Ingredient", text="Ingredient")
        tree.heading("GFS #", text="GFS #")
        tree.column("Qty", width=80)
        tree.column("Unit", width=100)
        tree.column("Ingredient", width=600)
        tree.column("GFS #", width=150)
        tree.pack(fill="both", expand=True, padx=20, pady=5)

        conn = get_db()
        c = conn.cursor()
        c.execute('''
            SELECT ri.quantity, ri.unit, i.name, ri.gfs_number, ri.ingredient_id
            FROM recipe_ingredients ri
            JOIN recipes r ON ri.recipe_id = r.recipe_id
            JOIN ingredients i ON ri.ingredient_id = i.ingredient_id
            WHERE r.name = ?
            ORDER BY ri.quantity DESC
        ''', (recipe_name,))
        
        for row in c.fetchall():
            values = (row[0], row[1], row[2], row[3] or "")
            iid = tree.insert("", "end", values=values)
            tree.item(iid, tags=(row[4], row[2]))  # store ingredient_id + name for sub-recipe check

        tree.bind("<Double-1>", lambda e: self.on_detail_double_click(tree, detail_win))

        ctk.CTkLabel(detail_win, text="Prep Method", font=ctk.CTkFont(size=18, weight="bold")).pack(anchor="w", padx=20, pady=(15,5))
        prep_text = ctk.CTkTextbox(detail_win, height=180)
        prep_text.pack(fill="x", padx=20, pady=5)
        c.execute("SELECT prep_method FROM recipes WHERE name=?", (recipe_name,))
        prep = c.fetchone()
        prep_text.insert("end", prep['prep_method'] if prep and prep['prep_method'] else "No prep instructions.")

        conn.close()

    def on_detail_double_click(self, tree, parent_win):
        selected = tree.selection()
        if not selected:
            return
        values = tree.item(selected[0])['values']
        ing_name = values[2]
        ing_id = tree.item(selected[0])['tags'][0]

        # Check if this is a sub-recipe
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name FROM recipes WHERE name = ?", (ing_name,))
        if c.fetchone():
            conn.close()
            self.show_recipe_detail_by_name(ing_name)   # open sub-recipe in new window
        else:
            conn.close()
            self.edit_gfs_number(tree, parent_win)

    def edit_gfs_number(self, tree, parent_window):
        selected = tree.selection()
        if not selected:
            return
        item = tree.item(selected[0])
        current_gfs = item['values'][3]
        ing_id = tree.item(selected[0])['tags'][0]

        new_gfs = ctk.CTkInputDialog(
            text=f"Current GFS #: {current_gfs or 'None'}\n\nEnter correct GFS number:",
            title="Edit GFS Number"
        ).get_input()
        
        if new_gfs is not None:
            conn = get_db()
            c = conn.cursor()
            c.execute("UPDATE recipe_ingredients SET gfs_number = ? WHERE ingredient_id = ?", 
                      (new_gfs.strip(), ing_id))
            conn.commit()
            conn.close()
            
            values = list(item['values'])
            values[3] = new_gfs.strip()
            tree.item(selected[0], values=values)
            messagebox.showinfo("Updated", f"GFS number saved: {new_gfs}")

    # ====================== GENERATE ORDER ======================
    def build_order_tab(self):
        tab = self.tabview.tab("Generate Order")
        ctk.CTkLabel(tab, text="Generate GFS Order — Catering / Client Requests", 
                     font=ctk.CTkFont(size=24, weight="bold")).pack(pady=10)

        control_frame = ctk.CTkFrame(tab)
        control_frame.pack(fill="x", padx=20, pady=5)
        ctk.CTkButton(control_frame, text="Refresh Recipe List", 
                      command=self.refresh_order_recipe_list).pack(side="left", padx=5)
        ctk.CTkButton(control_frame, text="Clear Order", 
                      command=self.clear_current_order, fg_color="red").pack(side="right", padx=5)

        split_frame = ctk.CTkFrame(tab)
        split_frame.pack(fill="both", expand=True, padx=20, pady=10)

        left_frame = ctk.CTkFrame(split_frame)
        left_frame.pack(side="left", fill="both", expand=True, padx=(0, 10))
        ctk.CTkLabel(left_frame, text="Available Recipes", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=5)
        self.order_recipe_tree = ttk.Treeview(left_frame, columns=("Recipe Name",), show="headings", height=15)
        self.order_recipe_tree.heading("Recipe Name", text="Recipe Name")
        self.order_recipe_tree.column("Recipe Name", width=600)
        self.order_recipe_tree.pack(fill="both", expand=True, padx=10, pady=5)
        
        add_frame = ctk.CTkFrame(left_frame)
        add_frame.pack(fill="x", padx=10, pady=5)
        ctk.CTkLabel(add_frame, text="Batches:").pack(side="left", padx=5)
        self.batch_entry = ctk.CTkEntry(add_frame, width=80)
        self.batch_entry.insert(0, "1")
        self.batch_entry.pack(side="left", padx=5)
        ctk.CTkButton(add_frame, text="Add to Order →", command=self.add_recipe_to_order).pack(side="left", padx=5)

        right_frame = ctk.CTkFrame(split_frame)
        right_frame.pack(side="left", fill="both", expand=True, padx=(10, 0))
        ctk.CTkLabel(right_frame, text="Current Order", font=ctk.CTkFont(size=16, weight="bold")).pack(pady=5)
        self.current_order_tree = ttk.Treeview(right_frame, columns=("Recipe", "Batches"), show="headings", height=15)
        self.current_order_tree.heading("Recipe", text="Recipe")
        self.current_order_tree.heading("Batches", text="Batches")
        self.current_order_tree.column("Recipe", width=400)
        self.current_order_tree.column("Batches", width=100)
        self.current_order_tree.pack(fill="both", expand=True, padx=10, pady=5)

        action_frame = ctk.CTkFrame(tab)
        action_frame.pack(fill="x", padx=20, pady=10)
        ctk.CTkButton(action_frame, text="Calculate Total Ingredients & Generate Order", 
                      font=ctk.CTkFont(size=16, weight="bold"),
                      command=self.calculate_and_show_order).pack(pady=10)

        self.results_text = ctk.CTkTextbox(tab, height=220)
        self.results_text.pack(fill="both", expand=True, padx=20, pady=(0,10))

        self.refresh_order_recipe_list()

    def refresh_order_recipe_list(self):
        for item in self.order_recipe_tree.get_children():
            self.order_recipe_tree.delete(item)
        conn = get_db()
        c = conn.cursor()
        c.execute("SELECT name FROM recipes ORDER BY name")
        for row in c.fetchall():
            self.order_recipe_tree.insert("", "end", values=(row[0],))
        conn.close()

    def add_recipe_to_order(self):
        selected = self.order_recipe_tree.selection()
        if not selected:
            messagebox.showwarning("Nothing selected", "Select a recipe first")
            return
        recipe_name = self.order_recipe_tree.item(selected[0])['values'][0]
        
        try:
            batches = float(self.batch_entry.get().strip())
            if batches <= 0:
                raise ValueError
        except:
            messagebox.showwarning("Invalid input", "Enter a valid number of batches")
            return

        for item in self.current_order_tree.get_children():
            if self.current_order_tree.item(item)['values'][0] == recipe_name:
                messagebox.showinfo("Already added", f"{recipe_name} is already in the order")
                return

        self.current_order_tree.insert("", "end", values=(recipe_name, batches))
        self.results_text.delete("1.0", "end")
        self.results_text.insert("end", f"✅ Added {recipe_name} × {batches} batch(es)\n")

    def clear_current_order(self):
        for item in self.current_order_tree.get_children():
            self.current_order_tree.delete(item)
        self.results_text.delete("1.0", "end")

    def calculate_and_show_order(self):
        order_items = []
        for item in self.current_order_tree.get_children():
            values = self.current_order_tree.item(item)['values']
            order_items.append((values[0], float(values[1])))

        if not order_items:
            messagebox.showwarning("Empty order", "Add at least one recipe first")
            return

        self.results_text.delete("1.0", "end")
        self.results_text.insert("end", "🔄 Calculating...\n\n")

        conn = get_db()
        c = conn.cursor()
        total_ingredients = {}

        for recipe_name, batches in order_items:
            c.execute("SELECT batch_size FROM recipes WHERE name=?", (recipe_name,))
            recipe_row = c.fetchone()
            recipe_batch_size = float(recipe_row['batch_size']) if recipe_row else 1.0
            scale_factor = batches / recipe_batch_size

            c.execute('''
                SELECT i.gfs_number, i.name, i.case_size, i.case_unit,
                       ri.quantity, ri.unit
                FROM recipe_ingredients ri
                JOIN ingredients i ON ri.ingredient_id = i.ingredient_id
                JOIN recipes r ON ri.recipe_id = r.recipe_id
                WHERE r.name = ?
            ''', (recipe_name,))
            
            for row in c.fetchall():
                gfs = row['gfs_number'] or "NO-GFS"
                name = row['name']
                case_size = float(row['case_size']) if row['case_size'] else 1.0
                qty = float(row['quantity']) * scale_factor
                
                key = (gfs, name)
                if key not in total_ingredients:
                    total_ingredients[key] = {
                        'name': name,
                        'gfs_number': gfs,
                        'total_qty': 0,
                        'unit': row['unit'],
                        'case_size': case_size,
                        'case_unit': row['case_unit'] or ''
                    }
                total_ingredients[key]['total_qty'] += qty

        conn.close()

        output = "📋 ORDER SUMMARY\n" + "="*60 + "\n\n"
        output += "RECIPE QUANTITIES:\n"
        for recipe, batches in order_items:
            output += f"   • {recipe}: {batches} batch(es)\n"
        output += "\nINGREDIENTS TO ORDER:\n"
        output += f"{'GFS #':<12} {'Item':<45} {'Qty':<10} {'Unit':<8} {'Cases':<8}\n"
        output += "-"*80 + "\n"

        order_data = []
        for key, data in total_ingredients.items():
            cases_needed = data['total_qty'] / data['case_size'] if data['case_size'] > 0 else 0
            cases_rounded = round(cases_needed, 2)
            output += f"{data['gfs_number']:<12} {data['name'][:44]:<45} {data['total_qty']:<10.2f} "
            output += f"{data['unit']:<8} {cases_rounded:<8}\n"
            
            order_data.append({
                'gfs_number': data['gfs_number'],
                'item_name': data['name'],
                'quantity_needed': round(data['total_qty'], 4),
                'unit': data['unit'],
                'cases_needed': cases_rounded,
                'case_size': data['case_size'],
                'case_unit': data['case_unit']
            })

        self.results_text.insert("end", output)

        if order_data:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M")
            csv_path = os.path.join("orders", f"gfs_order_{timestamp}.csv")
            df_order = pd.DataFrame(order_data)
            df_order.to_csv(csv_path, index=False)
            self.results_text.insert("end", f"\n✅ Order CSV exported:\n{os.path.abspath(csv_path)}\n")
            messagebox.showinfo("Success", f"Order saved as {os.path.basename(csv_path)}")

        self.results_text.see("end")

if __name__ == "__main__":
    app = App()
    app.mainloop()