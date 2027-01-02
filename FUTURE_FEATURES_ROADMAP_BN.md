# KR E-COMMERCE — ভবিষ্যৎ ফিচার ও কাজের তালিকা

এই নথি কাজের পরিকল্পনা; এখানে লেখা কোনো অসম্পূর্ণ সুবিধাকে Live/সম্পন্ন বলে গণ্য করা যাবে না।

## অ্যাডমিন থেকে ভবিষ্যৎ সেটআপ
- SMS/OTP: Provider নির্বাচন ও প্রস্তুতি-সুইচ; পরে অনুমোদিত API credentials, OTP expiry/rate limit, delivery test ও লগ যোগ করতে হবে।
- Courier: Steadfast, Pathao ও RedX আলাদা enable/disable; পরে প্রতিটির আলাদা credentials, booking/cancel, tracking, status webhook ও retry যোগ করে sandbox/live পরীক্ষা করতে হবে।
- Payments: bKash ও Nagad আলাদা enable/disable; পরে server-side create/execute/verify, signed callback/webhook, idempotency, refund/reconciliation এবং sandbox পরীক্ষা করতে হবে।
- Backup: schedule, storage ও retention পছন্দ; পরে encrypted cloud upload, backup integrity check, retention job, restore preview, pre-restore snapshot, confirmation ও rollback যোগ করতে হবে।
- Secret management: API secret সাধারণ settings table-এ plaintext রাখা যাবে না; encrypted secret vault/approved environment secret mechanism এবং rotation/audit দরকার।

## নিরাপত্তা ও স্থায়িত্ব — Live করার আগে বাধ্যতামূলক
- CSRF protection: সব state-changing POST form-এ token এবং server-side validation।
- Production secret key বাধ্যতামূলক; default development key দিয়ে production start বন্ধ।
- Admin login rate-limit, session cookie Secure/HttpOnly/SameSite, password/PIN policy এবং login audit।
- SQLite হলে persistent disk ও verified migration; ব্যবসা বাড়লে managed PostgreSQL migration পরিকল্পনা।
- Backup restore rehearsal ও data-integrity test; live database-এর ওপর সরাসরি পরীক্ষা নয়।
- NID/private uploads access control, file validation, size limits ও safe storage।

## অন্যান্য ভবিষ্যৎ সম্প্রসারণ
- নতুন courier/payment/SMS provider plugin adapter কাঠামো।
- বাংলা/ইংরেজি ভাষা, বিজ্ঞাপন মাধ্যম, coupon/review/support/notifications, detailed wallet, leaderboard, order tracking এবং admin activity log—প্রতিটি আলাদা acceptance test।
- কমিশন/র‍্যাঙ্ক/বিজ্ঞাপন কমিশনের নিয়ম পরিবর্তনের আগে owner approval ও হিসাবের regression test।

## বর্তমান কাজের অবস্থা
- Build7-এর integration settings পেজে স্বাধীন Steadfast/Pathao/RedX এবং bKash/Nagad প্রস্তুতি সুইচ যোগ করা হয়েছে।
- SMS/OTP ও backup-এর প্রস্তুতি পছন্দও আলাদা করে রাখা হয়েছে।
- এই সুইচগুলো configuration preference মাত্র; কোনো বাস্তব API চালু করে না।
- CSRF, Restore, live API adapters, scheduled cloud backup এবং full runtime tests এখনো বাকি।
- Flask runtime dependency এই কাজের পরিবেশে অনুপস্থিত; তাই এই ধাপে কেবল Python AST/static check হয়েছে।
- এই package offline work-in-progress; live site-এ upload করা যাবে না।
