# Deployment Safety — পরীক্ষাধীন Candidate

1. Live database-এ প্রয়োগ করবেন না।
2. প্রথমে production DB-এর verified backup নিয়ে আলাদা copy-তে migration rehearsal করতে হবে।
3. Render Free filesystem স্থায়ী নয়; Persistent Disk/নির্ভরযোগ্য external DB/storage ছাড়া SQLite-ভিত্তিক live deployment করবেন না।
4. KR_SECRET_KEY অবশ্যই Render Environment Variables-এ দীর্ঘ random secret হতে হবে; default fallback production-এ ব্যবহার করা যাবে না।
5. এই candidate-এ CSRF protection এখনো যোগ করা হয়নি; production deploy নিষিদ্ধ।
6. bKash/Nagad/courier/SMS integration settings বাস্তব provider API integration নয়; credentials ও provider verification দরকার।
7. Restore procedure এখনো বাস্তবে পরীক্ষা করা হয়নি।
