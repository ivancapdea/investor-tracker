import React from 'react';
import { LayoutDashboard, Coins, Crosshair, Newspaper } from 'lucide-react';
import type { TabId } from '../types/investments';

interface TabSelectorProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  cryptoCount: number;
  skinsCount: number;
}

export const TabSelector: React.FC<TabSelectorProps> = ({
  activeTab,
  onTabChange,
  cryptoCount,
  skinsCount,
}) => {
  const tabs = [
    {
      id: 'overview' as TabId,
      label: 'Resumen',
      icon: LayoutDashboard,
      badge: null,
    },
    {
      id: 'crypto' as TabId,
      label: 'Criptomonedas',
      shortLabel: 'Cripto',
      icon: Coins,
      badge: cryptoCount,
    },
    {
      id: 'skins' as TabId,
      label: 'CS Skins',
      icon: Crosshair,
      badge: skinsCount,
    },
    {
      id: 'news' as TabId,
      label: 'Noticias',
      icon: Newspaper,
      badge: null,
    },
  ];

  return (
    <div className="flex border border-zinc-800 bg-surface rounded-xl p-1 gap-1 max-w-fit">
      {tabs.map((tab) => {
        const Icon = tab.icon;
        const isActive = activeTab === tab.id;

        return (
          <button
            key={tab.id}
            type="button"
            aria-current={isActive ? 'page' : undefined}
            onClick={() => onTabChange(tab.id)}
            className={`flex items-center gap-1.5 lg:gap-2 px-2.5 lg:px-4 py-2 rounded-lg whitespace-nowrap text-xs lg:text-sm font-medium transition-all cursor-pointer ${
              isActive
                ? 'bg-zinc-800 text-white shadow-sm border border-zinc-700/80 font-semibold'
                : 'text-zinc-400 hover:text-zinc-200 hover:bg-zinc-800/40 border border-transparent'
            }`}
          >
            <Icon
              className={`hidden sm:block w-4 h-4 transition-colors ${
                isActive ? 'text-emerald-400' : 'text-zinc-400'
              }`}
            />
            {tab.shortLabel && <span className="lg:hidden">{tab.shortLabel}</span>}
            <span className={tab.shortLabel && 'hidden lg:inline'}>{tab.label}</span>
            {tab.badge !== null && (
              <span
                className={`hidden lg:inline ml-1 px-1.5 py-px rounded-full text-2xs font-semibold transition-colors ${
                  isActive
                    ? 'bg-zinc-700 text-zinc-200'
                    : 'bg-zinc-800/80 text-zinc-500'
                }`}
              >
                {tab.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
};
