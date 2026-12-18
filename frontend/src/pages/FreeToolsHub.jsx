import React from 'react';
import {
  FileSpreadsheet,
  BarChart3,
  Calculator,
  ArrowRight,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import FreeToolsLayout from '../components/FreeToolsLayout';
import { FREE_TOOLS } from '../data/freeTools';

const TOOL_ICONS = {
  'pdf-bank-statement-to-excel': FileSpreadsheet,
  'bank-statement-analyser': BarChart3,
  'uae-salary-savings-calculator': Calculator,
};

export default function FreeToolsHub({
  user = null,
  onNavigateHome,
  onOpenTool,
  onExploreDemo,
  onSignIn,
  onGetStarted,
  onBackToDashboard,
}) {
  return (
    <FreeToolsLayout
      user={user}
      onNavigateHome={onNavigateHome}
      onOpenTool={onOpenTool}
      onExploreDemo={onExploreDemo}
      onSignIn={onSignIn}
      onGetStarted={onGetStarted}
      onBackToDashboard={onBackToDashboard}
    >
      <section className="pt-10 pb-16 px-4 sm:px-6">
        <div className="max-w-5xl mx-auto space-y-10">
          <div className="text-center space-y-4 max-w-2xl mx-auto">
            <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-teal-500/10 border border-teal-500/30 text-teal-300 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5" />
              <span>Free UAE Personal Finance Tools • No Registration Required</span>
            </div>
            <h1 className="text-3xl sm:text-5xl font-extrabold text-white tracking-tight leading-[1.12]">
              Free Financial Tools for{' '}
              <span className="bg-gradient-to-r from-blue-400 via-cyan-400 to-teal-400 bg-clip-text text-transparent">
                UAE Residents
              </span>
            </h1>
            <p className="text-sm sm:text-base text-slate-300 leading-relaxed">
              Plan your monthly salary and savings, convert UAE bank PDFs into clean Excel
              workbooks, or analyse where your money really goes — completely free and private.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
            {FREE_TOOLS.map((tool) => {
              const Icon = TOOL_ICONS[tool.id] || Sparkles;
              return (
                <a
                  key={tool.id}
                  href={tool.path}
                  onClick={(e) => {
                    e.preventDefault();
                    if (onOpenTool) onOpenTool(tool.path);
                  }}
                  className="group p-6 rounded-2xl bg-slate-900/85 border border-slate-800 hover:border-blue-500/60 shadow-xl transition flex flex-col justify-between gap-5"
                >
                  <div className="space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="w-12 h-12 rounded-xl bg-blue-500/15 border border-blue-500/30 flex items-center justify-center text-blue-400 group-hover:scale-105 transition">
                        <Icon className="w-6 h-6" />
                      </div>
                      <span className="px-2.5 py-0.5 rounded-full bg-teal-500/15 border border-teal-500/30 text-teal-300 text-[11px] font-bold">
                        {tool.badge}
                      </span>
                    </div>
                    <div>
                      <h2 className="text-lg font-bold text-white group-hover:text-blue-300 transition">
                        {tool.name}
                      </h2>
                      <p className="text-xs sm:text-sm text-slate-400 mt-1.5 leading-relaxed">
                        {tool.description}
                      </p>
                    </div>
                  </div>
                  <div className="inline-flex items-center gap-1.5 text-xs font-bold text-blue-400 group-hover:text-blue-300">
                    <span>Open Tool</span>
                    <ArrowRight className="w-3.5 h-3.5 group-hover:translate-x-0.5 transition" />
                  </div>
                </a>
              );
            })}
          </div>

          <div className="p-5 rounded-2xl bg-slate-900/70 border border-slate-800 flex items-start gap-3 max-w-3xl mx-auto">
            <ShieldCheck className="w-5 h-5 text-teal-400 shrink-0 mt-0.5" />
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
              Every CardWise Free Tool works without an account, email address, or bank login.
              Calculations in our Salary &amp; Savings Calculator run 100% locally in your browser,
              and statement uploads are processed strictly in isolated temporary memory.
            </p>
          </div>
        </div>
      </section>
    </FreeToolsLayout>
  );
}
