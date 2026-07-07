import itertools
import json
import time
import mysql.connector
from DrissionPage import ChromiumPage

def scrape_any_product(page, url):
    """Scrapes a single product URL and returns its variant matrix."""
    print(f"\n[STARTING] Opening page: {url}")
    page.get(url)
    page.wait.load_start()
    # time.sleep(3.5)  

    attribute_blocks = page.eles("xpath://div[@data-product-attribute]")
    
    grouped_attribute_options = []
    attribute_names = []

    for block in attribute_blocks:
        label_ele = block.ele("xpath:.//label[contains(@class, 'form-label')]")
        label_text = label_ele.text.replace(":", "").replace("Required", "").strip() if label_ele else "Unknown Attribute"
        
        options_in_this_block = []
        
        spans = block.eles("xpath:.//span[contains(@class, 'form-option-variant') or contains(@class, 'swatch-label')]")
        for span in spans:
            txt = span.text.strip()
            if not txt:  
                txt = span.attr('title')
            if txt:
                options_in_this_block.append(txt.strip())
                
        # Strategy B: Fallback to radio input aria-labels if spans didn't return anything
        if not options_in_this_block:
            inputs = block.eles("xpath:.//input[@type='radio']")
            for inp in inputs:
                txt = inp.attr('aria-label')
                if txt:
                    options_in_this_block.append(txt.strip())

        # Clean duplicates while keeping original UI sequence order
        options_in_this_block = list(dict.fromkeys(options_in_this_block))
        
        if options_in_this_block:
            attribute_names.append(label_text)
            grouped_attribute_options.append(options_in_this_block)

    if not grouped_attribute_options:
        print(f"No dynamic attribute containers discovered on layout for: {url}")
        return []

    # Generate perfect cross-product combination arrays
    all_combinations = list(itertools.product(*grouped_attribute_options))
    
    print(f"Detected Attributes: {', '.join(attribute_names)}")
    print(f"Total dynamic variations to click through: {len(all_combinations)}")
    print("-" * 70)

    all_variants_data = []

    # Loop through combinations and execute clicks safely
    for combo in all_combinations:
        try:
            for option_value in combo:
                target_element = page.ele(f"xpath://span[(text()='{option_value}' or @title='{option_value}')] | //input[@aria-label='{option_value}']")
                if target_element:
                    target_element.click(by_js=True) 
            
            # time.sleep(0.4) 
        except Exception:
            continue

        # Extract updated price and SKU strings
        price_ele = page.ele("xpath://span[contains(@class, 'price--withoutTax')]")
        sku_ele = page.ele("xpath://dt[contains(text(), 'SKU')]/following-sibling::dd")
        
        current_price = price_ele.text.strip() if price_ele else "N/A"
        current_sku = sku_ele.text.strip() if sku_ele else "N/A"

        # Map current values dynamically to their descriptive label headers
        variant_info = {}
        for idx, attr_name in enumerate(attribute_names):
            variant_info[attr_name] = combo[idx]
        
        variant_info["price"] = current_price
        variant_info["sku"] = current_sku

        print(f"Scraped Variant -> {', '.join([f'{k}: {v}' for k, v in variant_info.items() if k not in ['price', 'sku']])} => Price: {current_price} | SKU: {current_sku}")
        all_variants_data.append(variant_info)

    return all_variants_data


if __name__ == '__main__':
    # --- 1. DATABASE CONFIGURATION ---
    db_config = {
        'host': 'localhost',
        'user': 'root',
        'password': 'actowiz',
        'database': 'buyplastic'
    }

    product_urls = []

    # Fetch URLs from Database using mysql.connector
    try:
        print("Connecting to the database...")
        connection = mysql.connector.connect(**db_config)
        cursor = connection.cursor()
        
        # Pull URLs where status is 0 (unprocessed)
        sql = "SELECT PRODUCT_URL FROM product_url WHERE status = 0"
        cursor.execute(sql)
        results = cursor.fetchall()
        
        product_urls = [row[0] for row in results if row[0]]
        print(f"Successfully retrieved {len(product_urls)} unprocessed URLs from database.")
        
    except mysql.connector.Error as err:
        print(f"Database collection error occurred: {err}")
        if 'connection' in locals() and connection.is_connected():
            connection.close()
        exit()

    # --- 2. SCRAPING PROCESSOR & UPDATE LOOP ---
    # Skips the first 25 URLs using your index array slice requirements [25:]
    if len(product_urls) > 25:
        browser_page = ChromiumPage()
        master_results = {}
        
        # Load the existing file data into master_results if it exists
        try:
            with open("all_data.json", "r", encoding="utf-8") as f:
                master_results = json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            master_results = {}

        # Loop through the list skipping the first 25 items
        for url in product_urls[25:]:
            product_data = scrape_any_product(browser_page, url)
            master_results[url] = product_data
            
            # Save data incrementally after each URL to prevent data loss
            with open("all_data.json", "w", encoding="utf-8") as f:
                json.dump(master_results, f, indent=2, ensure_ascii=False)
                
            # --- DATABASE UPDATE ROUTINE ---
            try:
                # Update the status column from 0 to 1 for this processed URL
                update_sql = "UPDATE product_url SET status = 1 WHERE PRODUCT_URL = %s"
                cursor.execute(update_sql, (url,))
                connection.commit()  # Push update directly to MySQL tables live
                print(f" [DB UPDATE] Changed status flag to 1 for: {url}")
            except mysql.connector.Error as db_err:
                print(f" ⚠️ Could not update status in DB for URL {url}: {db_err}")
                
        print("\nAll URLs processed successfully!")
    else:
        print("No valid URLs found to process after skipping the first 25 items.")

    # Close DB Connections cleanly at end of execution run
    if 'cursor' in locals():
        cursor.close()
    if 'connection' in locals() and connection.is_connected():
        connection.close()