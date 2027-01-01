# KR E-COMMERCE — ইনস্টল ও আপলোড নির্দেশিকা

## ফাইলগুলো
- `app.py` — ওয়েবসাইটের মূল Flask অ্যাপ।
- `requirements.txt` — প্রয়োজনীয় Python প্যাকেজ।
- `Procfile` — Render/Gunicorn চালুর নির্দেশ।
- `.env.example` — পরিবেশ ভেরিয়েবলের নমুনা।
- `COMMISSION_POLICY_BN.md` — কমিশন ও পদবির নিয়ম।

## GitHub-এ আপলোড
1. আপনার `khabir31909/kr-ecommerce` রিপোজিটরি খুলুন।
2. আগের `app.py` ফাইলটি খুলে Edit অথবা Upload files দিয়ে এই প্যাকেজের `app.py` দিয়ে প্রতিস্থাপন করুন।
3. `requirements.txt` এবং `Procfile` না থাকলে নতুন ফাইল হিসেবে যোগ করুন।
4. `README_BN.md` ও `COMMISSION_POLICY_BN.md` চাইলে রিপোজিটরিতে রাখুন।
5. Commit changes দিন। Render-এ Auto Deploy চালু থাকলে নতুন Deploy শুরু হবে।

**সতর্কতা:** `kr_ecommerce.sqlite3` ডাটাবেস ফাইল কখনো ডিলিট বা প্রতিস্থাপন করবেন না। এতে সদস্য, পণ্য ও অর্ডারের তথ্য থাকতে পারে। শুধু `app.py` ও প্রয়োজনীয় সেটআপ ফাইল আপডেট করবেন।

## Render সেটিংস
- Build Command: `pip install -r requirements.txt`
- Start Command: `gunicorn app:app`
- Environment Variable: `KR_ADMIN_PHONE=01636078308`
- Environment Variable: `KR_SECRET_KEY`-এ দীর্ঘ, অনুমান করা কঠিন গোপন মান দিন।

SQLite ডাটাবেস স্থায়ী রাখতে Render-এ Persistent Disk তৈরি ও mount করে `KR_DB_PATH`-এ সেই disk-এর ভেতরের ফাইল-পথ দিন। উদাহরণ: `/var/data/kr_ecommerce.sqlite3`। বিদ্যমান ডাটাবেস স্থানান্তরের আগে ব্যাকআপ নিন; পুরোনো ডাটাবেস মুছবেন না।

## অ্যাডমিন পেমেন্ট নম্বর
1. অ্যাডমিন ফোন `01636078308` দিয়ে লগইন করুন।
2. অ্যাডমিন প্যানেলে `পেমেন্ট নম্বর সেট করুন` চাপুন।
3. কোম্পানির বিকাশ ও নগদ নম্বর লিখে সংরক্ষণ করুন। আপাতত ফাঁকা রাখলেও চলবে; অর্ডার পেজে অ্যাডমিন পরে নম্বর যোগ করবেন লেখা দেখাবে।

## পেমেন্ট ও উত্তোলন
- অর্ডারে বিকাশ, নগদ অথবা ক্যাশ অন ডেলিভারি নির্বাচন করা যায়।
- বিকাশ/নগদ অর্ডারে গ্রাহক যে নম্বর থেকে টাকা পাঠিয়েছেন এবং Transaction ID লিখবেন।
- কমিশন উত্তোলনে সদস্য বিকাশ বা নগদ নম্বর দিয়ে আবেদন করবেন।
- অ্যাডমিন নিজে টাকা পাঠিয়ে আবেদনকে Paid করবেন অথবা Reject করবেন।
- কোনো স্বয়ংক্রিয় পেমেন্ট গেটওয়ে বা স্বয়ংক্রিয় টাকা পাঠানোর API সংযুক্ত নেই।

## গুরুত্বপূর্ণ নিরাপত্তা
- `.env.example` সরাসরি production-এ ব্যবহার করবেন না; `KR_SECRET_KEY` অবশ্যই বদলাবেন।
- NID ছবি `private_uploads` ফোল্ডারে রাখা হয় এবং অ্যাডমিন লগইন ছাড়া ডাউনলোড করা যায় না। সার্ভার/ডাটাবেস ব্যাকআপ সুরক্ষিত রাখুন।
- এই সংস্করণে SMS OTP, payment gateway এবং automated payout সংযুক্ত নেই।

## পরীক্ষা সম্পর্কে
কোডের Python syntax compile ও static checks করা হয়েছে। এই কাজের পরিবেশে Flask/Werkzeug ইনস্টল করা যায়নি (নেটওয়ার্ক অনুপলব্ধ), তাই live Flask runtime, browser flow বা Render deployment test করা সম্ভব হয়নি। আপলোডের পর Render Logs এবং ওয়েবসাইটে পরীক্ষা করুন।
