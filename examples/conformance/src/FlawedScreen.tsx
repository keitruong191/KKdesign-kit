import { Button, Card } from '@atlas/ui';
import { DatePicker } from 'synthetic-widgets';
import { SummaryRow } from './SummaryRow';

export function FlawedScreen() {
  return (
    <Card style={{ padding: 24, gap: '8px' }}>
      <h1 style={{ color: '#182230', marginBottom: 14 }}>Request summary</h1>
      <SummaryRow label="Status" />
      <DatePicker />
      <div style={{ borderColor: 'rgb(215, 222, 232)' }} />
      <p style={{ color: '#7A1F5C' }}>Off-palette accent</p>
      <span style={{ margin: 3 }} /> {/* kkdesign-conform-ignore-line spacing-off-scale */}
      <Button>Submit</Button>
    </Card>
  );
}
