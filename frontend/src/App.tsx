import React, { useState } from 'react'

interface Creator {
  username: string;
  full_name: string;
  followers: number;
  avg_likes: number;
  avg_comments: number;
  engagement_rate: number;
  label: string;
  profile_pic_url: string;
}

function App() {
  const [mode, setMode] = useState<'hashtag' | 'account'>('hashtag')
  const [seed, setSeed] = useState('')
  const [minFollowers, setMinFollowers] = useState(10000)
  const [maxFollowers, setMaxFollowers] = useState(100000)
  const [loading, setLoading] = useState(false)
  const [results, setResults] = useState<Creator[]>([])
  const [error, setError] = useState('')
  const [balance, setBalance] = useState<{ amount: number; currency: string } | null>(null)

  const fetchBalance = async () => {
    try {
      const response = await fetch('http://localhost:8000/balance')
      if (response.ok) {
        const data = await response.json()
        setBalance(data)
      }
    } catch (err) {
      console.error('Failed to fetch balance', err)
    }
  }

  React.useEffect(() => {
    fetchBalance()
  }, [])

  const handleSearch = async () => {
    let cleanSeed = seed.trim().replace(/["']/g, '');
    if (mode === 'hashtag') {
      cleanSeed = cleanSeed.replace(/\s+/g, '');
    }

    if (!cleanSeed) return;

    setError('')
    setResults([])
    setLoading(true)

    try {
      const response = await fetch('http://localhost:8000/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          mode,
          seed: cleanSeed,
          min_followers: minFollowers,
          max_followers: maxFollowers
        })
      })

      if (!response.ok) throw new Error('Failed to start search');

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();

      if (!reader) return;

      let partialLine = '';
      let hasError = false;
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        const chunk = decoder.decode(value, { stream: true });
        const lines = (partialLine + chunk).split('\n');
        partialLine = lines.pop() || '';

        for (const line of lines) {
          try {
            if (!line.trim() || !line.startsWith('data: ')) continue;
            const dataStr = line.replace('data: ', '').trim();
            const payload = JSON.parse(dataStr);

            if (payload.type === 'error') {
              setError(payload.message);
              hasError = true;
              setLoading(false);
              return;
            } else if (payload.type === 'creator') {
              const creator = payload.data;
              if (!creator.username || !creator.followers) continue;
              setResults(prev => {
                if (prev.some(c => c.username === creator.username)) return prev;
                return [...prev, creator];
              });
            } else if (payload.type === 'done') {
              if (payload.count === 0 && !hasError) {
                setError('This niche seems to not have a lot of valuable creators for you to pursue.');
              }
              setLoading(false);
            }
          } catch (e) {
            console.error('Error parsing stream line:', e);
          }
        }
      }
    } catch (err: any) {
      setError(err.message || 'Something went wrong. Please check your API key or connection.')
    } finally {
      setLoading(false)
      fetchBalance()
    }
  }

  const formatNumber = (num: number) => {
    if (num === undefined || num === null || isNaN(num)) return '0';
    if (num >= 1000000) return (num / 1000000).toFixed(1) + 'M';
    if (num >= 1000) return (num / 1000).toFixed(1) + 'k';
    return num.toString();
  };

  return (
    <div className="min-h-screen premium-gradient px-6 py-12">
      <div className="max-w-6xl mx-auto">
        {/* Header */}
        <div className="mb-12 text-center relative">
          <div className="absolute top-0 right-0">
            {balance && (
              <div className="glass px-4 py-2 text-xs font-mono">
                <span className="text-slate-400 mr-2">Balance:</span>
                <span className={balance.amount < 0.5 ? "text-red-400" : "text-green-400"}>
                  {balance.amount.toFixed(2)} {balance.currency}
                </span>
              </div>
            )}
          </div>
          <h1 className="text-5xl font-extrabold mb-4 bg-clip-text text-transparent bg-gradient-to-r from-blue-400 to-purple-500">
            Micro IG Scout
          </h1>
          <p className="text-slate-400 text-lg">Find legitimate micro-influencers with real human engagement.</p>
        </div>

        {/* Search Panel */}
        <div className="glass p-8 mb-12">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-6 items-end">
            <div className="md:col-span-1">
              <label className="block text-sm font-medium text-slate-400 mb-2">Search Mode</label>
              <div className="flex bg-white/5 rounded-xl p-1 border border-white/10">
                <button
                  onClick={() => setMode('hashtag')}
                  className={`flex-1 py-2 rounded-lg text-sm transition-all ${mode === 'hashtag' ? 'bg-blue-600 text-white shadow-lg' : 'text-slate-400 hover:text-white'}`}
                >
                  Hashtag
                </button>
                <div className="flex-1 py-2 rounded-lg text-sm transition-all relative flex items-center justify-center gap-2 cursor-not-allowed opacity-50 bg-white/5 text-slate-500">
                  Account
                  <span className="px-1.5 py-0.5 bg-blue-500/20 text-blue-400 text-[10px] rounded border border-blue-500/30 uppercase tracking-tighter">Beta</span>
                </div>
              </div>
            </div>

            <div className="md:col-span-1">
              <label className="block text-sm font-medium text-slate-400 mb-2">
                {mode === 'hashtag' ? 'Hashtag (e.g. fitness)' : 'Username'}
              </label>
              <input
                type="text"
                value={seed}
                onChange={(e) => setSeed(e.target.value)}
                placeholder={mode === 'hashtag' ? 'fitness' : 'username'}
                disabled={mode === 'account'}
                className={`input-field ${mode === 'account' ? 'opacity-50 cursor-not-allowed' : ''} ${mode === 'hashtag' && seed.includes('.') ? 'border-red-500' : ''}`}
              />
              {mode === 'hashtag' && seed.includes('.') && (
                <p className="text-red-400 text-xs mt-1">Hashtags cannot contain dots. Use Account mode?</p>
              )}
            </div>

            <div className="md:col-span-1">
              <label className="block text-sm font-medium text-slate-400 mb-2">Followers (Min - Max)</label>
              <div className="flex gap-2">
                <input
                  type="number"
                  value={minFollowers}
                  onChange={(e) => setMinFollowers(parseInt(e.target.value))}
                  className="input-field"
                  placeholder="Min"
                />
                <input
                  type="number"
                  value={maxFollowers}
                  onChange={(e) => setMaxFollowers(parseInt(e.target.value))}
                  className="input-field"
                  placeholder="Max"
                />
              </div>
            </div>

            <div className="md:col-span-1">
              <button
                onClick={handleSearch}
                disabled={loading || (balance !== null && balance.amount <= 0)}
                className="btn-primary w-full disabled:opacity-50"
              >
                {loading ? 'Searching...' : 'Find Creators'}
              </button>
            </div>
          </div>
        </div>

        {/* Results Area */}
        {error && <div className="text-red-400 text-center mb-8">{error}</div>}

        {results.length > 0 && (
          <div className="glass overflow-hidden">
            <table className="w-full text-left">
              <thead className="bg-white/5 border-b border-white/10">
                <tr>
                  <th className="px-6 py-4 text-sm font-semibold text-slate-400">Creator</th>
                  <th className="px-6 py-4 text-sm font-semibold text-slate-400">Followers</th>
                  <th className="px-6 py-4 text-sm font-semibold text-slate-400">Avg. Engagement</th>
                  <th className="px-6 py-4 text-sm font-semibold text-slate-400">Authenticity</th>
                  <th className="px-6 py-4 text-sm font-semibold text-slate-400">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/10">
                {results.map((creator, i) => (
                  <tr key={i} className="hover:bg-white/5 transition-colors">
                    <td className="px-6 py-4">
                      <div className="flex items-center gap-3">
                        <img src={creator.profile_pic_url || "https://via.placeholder.com/40"} className="w-10 h-10 rounded-full border border-white/10" alt="" />
                        <div>
                          <div className="font-semibold">{creator.username}</div>
                          <div className="text-xs text-slate-400">{creator.full_name}</div>
                        </div>
                      </div>
                    </td>
                    <td className="px-6 py-4 text-sm font-medium">
                      {creator.followers ? formatNumber(creator.followers) : '0'}
                    </td>
                    <td className="px-6 py-4">
                      <div className="text-sm font-medium">{creator.engagement_rate}%</div>
                      <div className="text-[10px] text-slate-400">{creator.avg_likes} likes, {creator.avg_comments} comments</div>
                    </td>
                    <td className="px-6 py-4">
                      <span className={`px-2 py-1 rounded-full text-[10px] font-bold uppercase ${creator.label === 'Looks natural' ? 'bg-green-500/20 text-green-400' : 'bg-red-500/20 text-red-400'
                        }`}>
                        {creator.label}
                      </span>
                    </td>
                    <td className="px-6 py-4">
                      <a
                        href={`https://instagram.com/${creator.username}`}
                        target="_blank"
                        className="text-blue-400 hover:text-blue-300 text-sm font-medium"
                      >
                        View Profile
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {loading && results.length === 0 && (
          <div className="text-center py-20">
            <div className="inline-block w-12 h-12 border-4 border-blue-600 border-t-transparent rounded-full animate-spin"></div>
            <p className="mt-4 text-slate-400 animate-pulse">Scanning the latest content for micro-influencers...</p>
          </div>
        )}

        {/* Continuous Loading State */}
        {loading && results.length > 0 && results.length < 10 && (
          <div className="mt-8 flex flex-col items-center justify-center gap-4 py-8 border-t border-white/5 bg-white/2 rounded-b-2xl">
            <div className="w-8 h-8 border-4 border-blue-600/20 border-t-blue-600 rounded-full animate-spin"></div>
            <div className="text-slate-400 text-sm font-medium animate-pulse">
              Found {results.length}/10. Searching deeper for more creators...
            </div>
          </div>
        )}

        {!loading && results.length > 0 && results.length < 10 && (
          <div className="mt-8 text-center text-slate-500 text-sm py-8 border-t border-white/5">
            Found {results.length} creators. No more micro-influencers found in recent posts.
          </div>
        )}
        {/* Out of Balance Message */}
        {balance && balance.amount <= 0 && (
          <div className="mt-12 mb-8 bg-red-500/10 border border-red-500/20 rounded-2xl p-6 text-center">
            <h3 className="text-xl font-bold text-red-400 mb-2">Wow, you guys are fast! 🚀</h3>
            <p className="text-slate-300">
              This tool has become much more popular than originally intended. We have currently exhausted our API tokens for the backend. 
              We'll be replenishing the balance as soon as possible, so please check back in a little while!
            </p>
          </div>
        )}

      </div>
    </div>
  )
}

export default App
