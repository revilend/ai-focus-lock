import { createClient } from '@supabase/supabase-js';

const supabase = createClient(
  process.env.SUPABASE_URL,
  process.env.SUPABASE_SERVICE_ROLE_KEY
);

const GROQ_MODELS = [
  'openai/gpt-oss-120b',
  'llama-3.3-70b-versatile',
  'llama-3.1-8b-instant'
];

async function callGroq(apiKey, messages) {
  for (const model of GROQ_MODELS) {
    try {
      const res = await fetch('https://api.groq.com/openai/v1/chat/completions', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${apiKey}`,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          model,
          messages,
          temperature: 0.6,
          max_tokens: 1024
        })
      });
      if (res.ok) {
        const data = await res.json();
        return data.choices[0].message.content;
      }
    } catch (_) {}
  }
  throw new Error('Groq xatosi');
}

async function callGemini(apiKey, messages) {
  const systemMsg = messages.find(m => m.role === 'system')?.content || '';
  const chatTurns = messages
    .filter(m => m.role !== 'system')
    .map(m => ({
      role: m.role === 'assistant' ? 'model' : 'user',
      parts: [{ text: m.content }]
    }));

  const res = await fetch(
    `https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(apiKey)}`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        system_instruction: { parts: [{ text: systemMsg }] },
        contents: chatTurns,
        generationConfig: { temperature: 0.6, maxOutputTokens: 1024 }
      })
    }
  );

  if (!res.ok) throw new Error('Gemini xatosi');
  const data = await res.json();
  return data.candidates?.[0]?.content?.parts?.[0]?.text || '';
}

async function callOpenRouter(apiKey, messages) {
  const res = await fetch('https://openrouter.ai/api/v1/chat/completions', {
    method: 'POST',
    headers: {
      'Authorization': `Bearer ${apiKey}`,
      'Content-Type': 'application/json',
      'HTTP-Referer': 'https://revilend.app',
      'X-Title': 'FocusLock AI'
    },
    body: JSON.stringify({
      model: 'openrouter/free',
      messages,
      temperature: 0.6,
      max_tokens: 1024
    })
  });

  if (!res.ok) throw new Error('OpenRouter xatosi');
  const data = await res.json();
  return data.choices[0].message.content;
}

async function runAIWithFailover({ preferredProvider, userKey, isAdmin, messages }) {
  const keys = {
    groq: preferredProvider === 'groq' && userKey ? userKey : (isAdmin ? process.env.DEFAULT_GROQ_KEY : ''),
    gemini: preferredProvider === 'gemini' && userKey ? userKey : (isAdmin ? process.env.DEFAULT_GEMINI_KEY : ''),
    openrouter: preferredProvider === 'openrouter' && userKey ? userKey : (isAdmin ? process.env.DEFAULT_OPENROUTER_KEY : '')
  };

  const order = [preferredProvider, 'groq', 'gemini', 'openrouter'].filter(
    (v, i, arr) => v && arr.indexOf(v) === i
  );

  for (const provider of order) {
    const key = keys[provider];
    if (!key) continue;
    try {
      if (provider === 'groq') return await callGroq(key, messages);
      if (provider === 'gemini') return await callGemini(key, messages);
      if (provider === 'openrouter') return await callOpenRouter(key, messages);
    } catch (_) {}
  }

  throw new Error('Ishchi AI kaliti topilmadi yoki barcha limitlar toʻldi.');
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    return res.status(405).json({ error: 'Faqat POST soʻrov qabul qilinadi' });
  }

  try {
    const authHeader = req.headers.authorization || '';
    const jwt = authHeader.replace('Bearer ', '').trim();
    if (!jwt) return res.status(401).json({ error: 'Token yoʻq' });

    const { data: { user }, error: authError } = await supabase.auth.getUser(jwt);
    if (authError || !user) return res.status(401).json({ error: 'Token notoʻgʻri' });

    const userApiKey = (req.headers['x-api-key'] || '').trim();
    const preferredProvider = (req.headers['x-ai-provider'] || req.body?.provider || 'groq').toLowerCase();
    const isAdmin = user.email === process.env.ADMIN_EMAIL;

    const { message, subject = 'Turk tili (Yeni İstanbul A1/A2)' } = req.body;
    if (!message) return res.status(400).json({ error: 'Xabar boʻsh' });

    await supabase.from('messages').insert({
      user_id: user.id,
      role: 'user',
      content: message
    });

    const { data: summaryRow } = await supabase
      .from('memory_summary')
      .select('summary')
      .eq('user_id', user.id)
      .single();

    const memoryText = summaryRow?.summary || `Yoʻnalish: ${subject}.`;

    const { data: recentMsgs } = await supabase
      .from('messages')
      .select('role, content')
      .eq('user_id', user.id)
      .order('id', { ascending: false })
      .limit(8);

    const history = (recentMsgs || []).reverse();

    const systemPrompt = `Sen talabchan, do'stona AI ustoz va intizom nazoratchisisan. O'zbek tilida javob ber.
Yo'nalish: ${subject}.
Muhrlangan xotira: ${memoryText}

QOIDALAR:
1. Foydalanuvchiga aniq vazifa ber (so'z tarjimasi, grammatika mashqi yoki gap tuzish).
2. Javoblarni qat'iy tekshir; xato ko'p bo'lsa yoki chala bo'lsa, qayta ishlashni talab qil.
3. FAQAT vazifa kamida 85-90% to'g'ri bajarilganda javob oxiriga [UNLOCK:45] yoz. Aks holda BU BELGINI YOZMA.`;

    const aiReplyRaw = await runAIWithFailover({
      preferredProvider,
      userKey: userApiKey,
      isAdmin,
      messages: [{ role: 'system', content: systemPrompt }, ...history]
    });

    const unlockMatch = aiReplyRaw.match(/\[UNLOCK:(\d+)\]/);
    let unlockedMinutes = 0;
    const cleanReply = aiReplyRaw.replace(/\[UNLOCK:\d+\]/g, '').trim();

    if (unlockMatch) {
      unlockedMinutes = parseInt(unlockMatch[1], 10) || 45;
      const unlockUntil = new Date(Date.now() + unlockedMinutes * 60 * 1000).toISOString();
      await supabase.from('lock_state').upsert({
        user_id: user.id,
        unlocked_until: unlockUntil,
        updated_at: new Date().toISOString()
      });
    }

    await supabase.from('messages').insert({
      user_id: user.id,
      role: 'assistant',
      content: cleanReply
    });

    const { count } = await supabase
      .from('messages')
      .select('*', { count: 'exact', head: true })
      .eq('user_id', user.id);

    if (unlockedMinutes > 0 || (count && count % 10 === 0)) {
      const newSummary = await runAIWithFailover({
        preferredProvider,
        userKey: userApiKey,
        isAdmin,
        messages: [
          {
            role: 'system',
            content: 'Eski xulosa va oxirgi xabarlarni birlashtirib, oʻtilgan mavzular va xatolarni 4-5 qatorda qisqa oʻzbek tilida yoz.'
          },
          {
            role: 'user',
            content: `Eski xulosa: ${memoryText}\n\nYangi xabarlar:\n${history.map(m => `${m.role}: ${m.content}`).join('\n')}`
          }
        ]
      });

      await supabase.from('memory_summary').upsert({
        user_id: user.id,
        summary: newSummary,
        updated_at: new Date().toISOString()
      });
    }

    return res.status(200).json({
      reply: cleanReply,
      unlocked: unlockedMinutes > 0,
      unlockedMinutes
    });
  } catch (err) {
    return res.status(500).json({ error: err.message });
  }
    }
    
