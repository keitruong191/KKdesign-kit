import React from 'react';

export function PrimaryButton({ label }: { label: string }) {
  return <button>{label}</button>;
}

export const BUTTON_SIZES = ['s', 'm'];
