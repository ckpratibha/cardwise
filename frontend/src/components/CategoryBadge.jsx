import React from 'react';
import * as Icons from 'lucide-react';

export default function CategoryBadge({ name, color, icon, size = 'sm' }) {
  const IconComponent = Icons[icon] || Icons.Tag;
  const isSm = size === 'sm';

  return (
    <span
      className={`inline-flex items-center gap-1.5 font-medium rounded-full ${
        isSm ? 'px-2.5 py-0.5 text-xs' : 'px-3 py-1 text-sm'
      }`}
      style={{
        backgroundColor: `${color || '#6366f1'}20`,
        color: color || '#818cf8',
        border: `1px solid ${color || '#6366f1'}40`,
      }}
    >
      <IconComponent className={isSm ? 'w-3 h-3' : 'w-4 h-4'} />
      <span>{name || 'Uncategorized'}</span>
    </span>
  );
}
