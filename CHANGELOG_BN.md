# পরিবর্তন লগ — Candidate (পরীক্ষাধীন)

- সর্বশেষ GitHub `app.py`-এর সাথে Master WIP-এর অতিরিক্ত সদস্য/ওয়ালেট/কুপন/রিভিউ/সাপোর্ট/ট্র্যাকিং/QR/ভাষা/ব্যাকআপ ফিচার একত্র করার ভিত্তি নেওয়া হয়েছে।
- সদস্যের account access (`active`) থেকে আলাদা `purchase_qualified` ফিল্ড যোগ করা হয়েছে।
- Delivered পণ্যের মোট মূল্য ৳১,০০০ হলে purchase qualification হবে; delivery/service charge গণনা হবে না।
- Buyer ৫% কেবল account-enabled ও purchase-qualified সদস্য পাবে।
- Advertiser ৫% কমিশন `advertiser_5_percent_from_reserve` নামে Reserve allocation হিসেবে চিহ্নিত।
- Commission generation configuration ১–২০ অনুযায়ী ancestor traversal করা হয়েছে।
- Order status পরিবর্তনে purchase qualification পুনর্গণনা করা হয়।

এটি এখনো production release নয়। Flask runtime/browser test, CSRF, database backup/restore rehearsal, payment/courier/SMS provider integration, and live database migration rehearsal বাকি।

## Product category selection
- Added five product categories: Garments, Electronics, Cosmetics, Consumer, and Food Supplement.
- Admin can choose a category while adding or editing a product.
- Shop page provides category filters and displays each product's category.
- Existing databases receive a safe `products.category` column migration; existing products default to `Consumer` without deleting product or order data.
