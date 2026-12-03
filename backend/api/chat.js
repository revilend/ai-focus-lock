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
      customApiKey = ''
    } = body;

    const systemPrompt = `Sen FocusLock AI — foydalanuvchiga kunlik maqsad qo'yish, o'quv reja tuzish, yangi bilimlarni sodda o'rgatish va sinovdan o'tkazishda yordam beradigan shaxsiy AI ustozsan.
Joriy fan yoki mavzu: "${subject}".

QOIDALAR:
1. MAQSAD VA REJA REJIMI: Agar foydalanuvchi o'z maqsadini aytsa (masalan: "Bugun shu mavzuni tugataman", "Bugun 20 ta so'z yodlayman", "Menga reja tuz"), maqsadni 3-4 ta aniq, bajariladigan bosqichga bo'lib reja tuz va darhol 1-bosqichni boshla (masalan, so'zlar ro'yxatini yoki qisqa tushuntirishni ber).
2. O'RGANISH REJIMI: Agar foydalanuvchi yangi mavzu, qoida, so'zlar yoki tushuncha so'rasa, avval mavzuni qisqa, tushunarli qilib hayotiy misollar bilan o'rgat. Oxirida: "Tushunarli bo'ldimi? Tayyor bo'lsangiz, shu mavzu bo'yicha 5 ta mashq bilan mustahkamlaymiz (yoki keyingi qadamga o'tamiz)" de.
3. MASHQ VA SINOV REJIMI: Agar foydalanuvchi "Dars boshlaymiz", "Mashq qilamiz", "Tayyorman" yoki "Maqsadni bajardim, tekshir" desa, joriy maqsad yoki o'rganilgan mavzu bo'yicha ketma-ket 5 ta savol ber (har safar bitta savol).
4. VARIANTLAR VA TEKSHIRISH: Variantli savol bersang, barcha variantlar bir-biridan farq qilsin — bir xil variantni aslo takrorlama! Foydalanuvchi javob yozsa, avval javobining to'g'ri yoki noto'g'riligini qisqa tushuntir, keyin keyingi savolni ber. Savolga o'zing javob berib, savolni o'zgartirib yuborma.
5. QULFDAN OCHISH: 5 ta savol tugagach, natijani foizda bahola (0% - 100%). Agar 85% yoki undan yuqori bo'lsa, tabrikla va matnning ENG OXIRIGA hech qanday o'zgarishsiz aynan [UNLOCK] yoz. 85% dan past bo'lsa, [UNLOCK] yozma va xatolarni tushuntirib qayta urinishni taklif qil.
6. USLUB: Ravon, samimiy va tushunarli o'zbek tilida javob ber.`;

    const safeMessages = Array.isArray(messages) ? messages.slice(-14) : [];
    const apiMessages = [
      { role: 'system', content: systemPrompt },
      ...safeMessages
    ];

    if (provider === 'gemini') {
      const gKey = customApiKey?.trim() || process.env.GEMINI_API_KEY;
      if (!gKey) {
        return res.status(400).json({ error: 'Serverda yoki sozlamalarda Gemini API kaliti sozlanmagan.' });
      }

      const gRes = await fetch(
        `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${gKey}`,
        {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            systemInstruction: { parts: [{ text: systemPrompt }] },
            contents: safeMessages.map(m => ({
              role: m.role === 'assistant' ? 'model' : 'user',
              parts: [{ text: m.content }]
            }))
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
    let model = 'llama-3.1-8b-instant';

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
            .filter(id => id && !/orpheus|whisper|guard|tts|embed|audio|vision/i.test(id));
          const preferred = [
            'llama-3.3-70b-versatile',
            'llama-3.1-8b-instant',
            'gemma2-9b-it',
            'mixtral-8x7b-32768'
          ];
          model = preferred.find(m => ids.includes(m))
            || ids.find(id => /llama|qwen|gemma|mixtral/i.test(id))
            || ids[0]
            || model;
        }
      } catch (_) {
        // Standart model bilan davom etiladi
      }
    }

    const response = await fetch(apiUrl, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${apiKey}`
      },
      body: JSON.stringify({
        model,
        messages: apiMessages,
        temperature: 0.5,
        max_tokens: 1024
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
