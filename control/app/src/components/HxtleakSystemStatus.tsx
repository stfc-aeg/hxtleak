import { Alert, Col, Row } from 'react-bootstrap';
import { TitleCard } from '@dssg/odin-react';

import type { Outlet, SystemTree } from '../types';

interface StatusIndicatorProps {
  text: string;
  variant: string;
}

/** A coloured status "lamp". odin-react has no equivalent component. */
const StatusIndicator = ({ text, variant }: StatusIndicatorProps) => (
  <Alert variant={variant}>{text}</Alert>
);

const flagStatus = (name: string, flag: boolean | undefined, setVariant: string) => {
  // Show the flag as set until the first update arrives, matching the fail-safe hardware state
  const set = flag ?? true;
  return { text: `${name}: ${set ? 'yes' : 'no'}`, variant: set ? setVariant : 'success' };
};

const outletStatus = (name: string, outlet: Outlet | undefined) => {
  const state = outlet?.state ?? false;
  const text = !outlet?.enabled ? 'disabled' : (state ? 'on' : 'off');
  return { text: `${name}: ${text}`, variant: state ? 'success' : 'warning' };
};

interface HxtleakSystemStatusProps {
  state?: SystemTree;
}

const HxtleakSystemStatus = ({ state }: HxtleakSystemStatusProps) => {

  const indicators = [
    { key: 'fault', ...flagStatus('Fault', state?.fault, 'danger') },
    { key: 'warning', ...flagStatus('Warning', state?.warning, 'warning') },
    { key: 'chiller', ...outletStatus('Chiller', state?.outlets.chiller) },
    { key: 'daq', ...outletStatus('DAQ', state?.outlets.daq) },
  ];

  return (
    <TitleCard title="System status">
      <Row>
        {indicators.map(({ key, text, variant }) => (
          <Col key={key}>
            <StatusIndicator text={text} variant={variant} />
          </Col>
        ))}
      </Row>
    </TitleCard>
  );
};

export default HxtleakSystemStatus;
