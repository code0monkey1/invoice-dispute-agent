import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Zap, User } from 'lucide-react'
import { useAuth } from '../contexts/auth'

export default function Layout({ children }: { children: ReactNode }) {
  const { user, isGuest, signOut } = useAuth()

  return (
    <div className="min-h-screen bg-mesh noise text-ink">
      <header className="sticky top-0 z-50 bg-white/75 backdrop-blur-xl border-b border-orange-100/70">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between gap-4">
          <Link to="/dashboard" className="flex items-center gap-3 group">
            <span className="w-10 h-10 rounded-xl bg-gradient-to-br from-[#FF6B35] to-[#FF8F65] text-white shadow-lg shadow-orange-300/40 group-hover:shadow-orange-400/50 transition-shadow flex items-center justify-center">
              <Zap className="w-5 h-5" strokeWidth={2.5} />
            </span>
            <div>
              <span className="block font-bold text-lg text-gray-900 leading-tight font-[family-name:var(--font-heading)] tracking-tight">
                Invoice<span className="text-[#FF6B35]">Chaser</span>
              </span>
              <span className="hidden sm:block text-[10px] font-medium text-gray-400 uppercase tracking-[0.15em] leading-tight">
                AI Payment Recovery
              </span>
            </div>
          </Link>

          {user && (
            <div className="flex items-center gap-3 sm:gap-4">
              {user.picture ? (
                <img src={user.picture} alt="" className="w-8 h-8 rounded-full ring-2 ring-orange-100" referrerPolicy="no-referrer" />
              ) : (
                <span className="w-8 h-8 rounded-full bg-gradient-to-br from-[#FF6B35] to-[#FF8F65] text-white shadow-sm flex items-center justify-center">
                  <User className="w-4 h-4" />
                </span>
              )}
              <span className="hidden sm:inline text-sm text-gray-600">
                {isGuest ? (
                  <span className="inline-flex items-center gap-2">
                    <span className="font-semibold text-gray-800">{user.name || 'Guest'}</span>
                    <span className="rounded-full bg-violet-50 border border-violet-200/70 text-violet-700 text-xs font-bold px-2.5 py-0.5">Demo</span>
                  </span>
                ) : (
                  user.email
                )}
              </span>
              <button onClick={signOut} className="text-sm font-semibold text-gray-500 hover:text-[#FF6B35] transition-colors">
                {isGuest ? 'Exit demo' : 'Sign out'}
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8 sm:py-10">
        {children}
      </main>
    </div>
  )
}
