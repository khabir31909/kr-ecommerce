# KR E-COMMERCE — Build 7 (Integration Preferences)

এই সংস্করণে অ্যাডমিন প্যানেলে **API ও ব্যাকআপ সেটিংস** পৃষ্ঠা যোগ করা হয়েছে।

## কোথায় পাবেন
অ্যাডমিন প্যানেল → API ও ব্যাকআপ সেটিংস

## এখন যা সংরক্ষণ করা যায়
- SMS OTP provider পছন্দ (SSL Wireless / Twilio / অন্য / পরে)
- Courier provider পছন্দ (Steadfast / Pathao / RedX / পরে)
- Payment provider পছন্দ (bKash / Nagad / উভয় / ম্যানুয়াল)
- Backup schedule পছন্দ (ম্যানুয়াল / দৈনিক / সাপ্তাহিক)
- Backup storage পছন্দ (S3-compatible / Google Drive / পরে)
- Backup retention (১–৩৬৫ দিন)

## গুরুত্বপূর্ণ সীমাবদ্ধতা
এটি **শুধু পছন্দ/সেটিংস সংরক্ষণ করে**। কোনো SMS, কুরিয়ার, পেমেন্ট বা ক্লাউড API সংযোগ সক্রিয় করে না। API credentials কখনো এই ফর্মে বা chat-এ দেবেন না; অনুমোদিত provider নির্বাচন ও server-side integration তৈরির পর Render Environment Variables-এ রাখতে হবে।

স্বয়ংক্রিয় ক্লাউড ব্যাকআপ এবং Restore এই সংস্করণে চালু নয়। বর্তমান SQLite ডেটাবেজে কোনো Restore অপারেশন চালানো হয় না।

## ডেটা সুরক্ষা
এই পরিবর্তনে নতুন কোনো ব্যবসায়িক টেবিল মুছে ফেলা বা ডেটাবেজ ফাইল প্রতিস্থাপন করা হয়নি। তবে Render Free filesystem ephemeral হওয়ায় বর্তমান লাইভ ডেটার নিশ্চিত ব্যাকআপ ছাড়া লাইভ deploy করবেন না। আগে আলাদা করে বর্তমান ডেটাবেজ ব্যাকআপ নিশ্চিত করুন।

### পণ্য ক্যাটাগরি
অ্যাডমিন প্যানেল থেকে পণ্য যোগ/এডিট করার সময় Garments, Electronics, Cosmetics, Consumer অথবা Food Supplement নির্বাচন করুন। দোকান পেজে ক্রেতারা এই ক্যাটাগরি দিয়ে পণ্য ফিল্টার করতে পারবেন। পুরোনো ডেটাবেজে নতুন category কলাম স্বয়ংক্রিয়ভাবে যোগ হয়; আগের পণ্য Consumer হিসেবে চিহ্নিত হবে।
