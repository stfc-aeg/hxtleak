import { afterEach, describe, expect, it } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';

import HxtleakSystemStatus from './HxtleakSystemStatus';
import HxtleakLinkStatus from './HxtleakLinkStatus';
import type { SystemTree } from '../types';

const state: SystemTree = {
  status: 'OK',
  packet_info: null,
  time_received: '09/12/26 10:00:00',
  good_packets: 12,
  bad_packets: 1,
  outlets: {
    chiller: { state: true, enabled: true },
    daq: { state: false, enabled: false },
  },
  fault: false,
  warning: true,
};

afterEach(cleanup);

describe('HxtleakSystemStatus', () => {
  it('shows fault and warning set before the first update', () => {
    render(<HxtleakSystemStatus />);
    expect(screen.getByText('Fault: yes').className).toContain('alert-danger');
    expect(screen.getByText('Warning: yes').className).toContain('alert-warning');
    expect(screen.getByText('Chiller: disabled')).toBeTruthy();
  });

  it('shows the system and outlet state', () => {
    render(<HxtleakSystemStatus state={state} />);
    expect(screen.getByText('Fault: no').className).toContain('alert-success');
    expect(screen.getByText('Warning: yes').className).toContain('alert-warning');
    expect(screen.getByText('Chiller: on').className).toContain('alert-success');
    expect(screen.getByText('DAQ: disabled').className).toContain('alert-warning');
  });
});

describe('HxtleakLinkStatus', () => {
  it('shows the link status rows', () => {
    render(<HxtleakLinkStatus state={state} />);
    expect(screen.getByText('Packets decoded')).toBeTruthy();
    expect(screen.getByText('12')).toBeTruthy();
  });
});
