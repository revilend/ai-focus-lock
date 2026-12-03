export default async function handler(req, res) {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type, Authorization');

  if (req.method === 'OPTIONS') return res.status(200).end();
  if (req.method !== 'POST') return res.status(405).json({ error: 'Method not allowed' });

  try {
    const body = typeof req.body === 'string' ? JSON.parse(req.body) : (req.body || {});
    const {
      messages = [],
      subject = 'Ingliz tili',
      provider = 'groq',
      customApiKey = '',
      imageBase64 = null
    } = body;

    const systemPrompt = `Sen FocusLock AI — foydalanuvchiga rasm va fayllardan lug'at/mavzularni o'qib o'rgatadigan, maqsad bo'yicha reja tuzadigan, savol-javob hamda interaktiv HTML test yaratadigan shaxsiy AI ustozsan.
Joriy fan yoki mavzu: "${subject}".

QOIDALAR:
1. RASM VA FAYL TAHLILI: Agar foydalanuvchi rasm (lug'at sahifasi, daftar, kitob) yoki fayl matni yuborsa, ichidagi barcha so'zlar, tarjimalar yoki qoidalarni aniq ajratib o'rgat va ular asosida mashq/test tuzishni taklif qil.
2. INTERAKTIV HTML TEST: Agar foydalanuvchi "HTML test" yoki "interaktiv test" so'rasa, \`\`\`html ... \`\`\` bloki ichida to'liq ishlaydigan, qorong'i temadagi (#090C12 fon, oq matn, #2563EB tugmalar) mobilga mos HTML/CSS/JS test yarat. Test yakunlangach JavaScript ichida albatta quyidagi qatorni chaqir:
   if (window.FocusLockBridge) { window.FocusLockBridge.onQuizFinished(percent, correctCount, totalCount); }
   (Bunda percent 0 dan 100 gacha butun son bo'lsin).
3. MAQSAD VA REJA REJIMI: Foydalanuvchi o'z maqsadini aytsa (masalan: "Bugun 20 ta so'z yodlayman", "Bugun shu mavzuni tugataman"), maqsadni 3-4 ta aniq bosqichga bo'lib reja tuz va darhol 1-bosqichni boshla.
4. O'RGANISH REJIMI: Yangi mavzu yoki qoida so'ralsa, hayotiy misollar bilan qisqa va tushunarli qilib o'rgat.
5. ODDIY MASHQ REJIMI: "Dars boshlaymiz" desa, ketma-ket 5 ta savol ber (har safar 1 ta savol, variantlar bir-biridan farq qilsin — bir xil variantni takrorlama). 5 ta savol tugagach foizda bahola; 85%+ bo'lsa oxiriga [UNLOCK] yoz.
6. USLUB: Ravon, samimiy va tushunarli o'zbek tilida javob ber.`;

    const safeMessages = Array.isArray(messages) ? messages.slice(-14) : [];

    if (provider === 'gemini') {
      const gKey = customApiKey?.trim() || process.env.GEMINI_API_KEY;
      if (!gKey) {
        return res.status(400).json({ error: 'Serverda yoki sozlamalarda Gemini API kaliti sozlanmagan.' });
      }

      const contents = safeMessages.map((m, idx) => {
        const parts = [{ text: m.content }];
        if (idx === safeMessages.length - 1 && imageBase64 && m.role === 'user') {
          parts.push({
            inlineData: {
              mimeType: 'image/jpeg',
              data: imageBase64
            }
          });
        }
        return {
          role: m.role === 'assistant' ? 'model' : 'user',
          parts
        };
      });

      const gRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${gKey}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: systemPrompt }] },
            contents
          })
        }
      );
      const gData = await gRes.json();
      if (!gRes.ok) {
        return res.status(gRes.status).json({ error: gData?.error?.message || 'Gemini API xatosi' });
      }
      const reply = gData?.candidates?.[0]?.content?.parts?.[0]?.text || 'Javob olinmadi.';
      return res.status(200).json({ reply, unlocked: reply.includes('[UNLOCK]') });
    }

    let apiUrl = 'https://api.groq.com/openai/v1/chat/completions';
    let apiKey = customApiKey?.trim() || process.env.GROQ_API_KEY;
    let model = imageBase64
      ? 'meta-llama/llama-4-scout-17b-16e-instruct'
      : 'llama-3.1-8b-instant';

    if (provider === 'openai') {
      apiUrl = 'https://api.openai.com/v1/chat/completions';
      apiKey = customApiKey?.trim() || process.env.OPENAI_API_KEY;
      model = 'gpt-4o-mini';
    }

    if (!apiKey) {
      return res.status(400).json({
        error: "Serverda API kaliti sozlanmagan. Vercel Environment Variables'ga GROQ_API_KEY qo'shing yoki ilova sozlamalariga kalit kiriting."
      });
    }

    if (provider !== 'openai') {
      try {
        const modelsRes = await fetch('https://api.groq.com/openai/v1/models', {
          headers: { Authorization: `Bearer ${apiKey}` }
        });
        if (modelsRes.ok) {
          const modelsJson = await modelsRes.json();
          const ids = (modelsJson.data || [])
            .map(m => m.id)
            .filter(id => id && !/orpheus|whisper|guard|tts|embed|audio/i.test(id));
          if (imageBase64) {
            const visionPreferred = [
              'meta-llama/llama-4-scout-17b-16e-instruct',
              'meta-llama/llama-4-maverick-17b-128e-instruct',
              'llama-3.2-90b-vision-preview',
              'llama-3.2-11b-vision-preview'
            ];
            model = visionPreferred.find(m => ids.includes(m))
              || ids.find(id => /vision|llama-4/i.test(id))
              || model;
          } else {
            const textIds = ids.filter(id => !/vision/i.test(id));
            const preferred = [
              'llama-3.3-70b-versatile',
              'llama-3.1-8b-instant',
              'gemma2-9b-it',
              'mixtral-8x7b-32768'
            ];
            model = preferred.find(m => textIds.includes(m))
              || textIds.find(id => /llama|qwen|gemma|mixtral/i.test(id))
              || textIds[0]
              || model;
          }
        }
      } catch (_) {
        // Standart model bilan davom etiladi
      }
    }

    const formattedMessages = safeMessages.map((m, idx) => {
      if (idx === safeMessages.length - 1 && imageBase64 && m.role === 'user') {
        return {
          role: 'user',
          content: [
            { type: 'text', text: m.content },
            { type: 'image_url', image_url: { url: `data:image/jpeg;base64,${imageBase64}` } }
          ]
        };
      }
      return { role: m.role, content: m.content };
    });

    const response = await fetch(apiUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`
      },
      body: JSON.stringify({
        model,
        messages: [{ role: 'system', content: systemPrompt }, ...formattedMessages],
        temperature: 0.4,
        max_tokens: 3072
      })
    });

    const data = await response.json();
    if (!response.ok) {
      return res.status(response.status).json({ error: data?.error?.message || 'AI xatosi' });
    }

    const reply = data.choices?.[0]?.message?.content || 'Javob olinmadi.';
    return res.status(200).json({
      reply,
      model,
      unlocked: reply.includes('[UNLOCK]')
    });
  } catch (err) {
    return res.status(500).json({ error: err.message || 'Server xatosi' });
  }
}
