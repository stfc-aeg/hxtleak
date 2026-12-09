import { Col, Row } from 'react-bootstrap';
import { EndpointCheckbox, TitleCard } from '@dssg/odin-react';
import type { AdapterEndpoint } from '@dssg/odin-react';

import type { SystemTree } from '../types';

interface HxtleakControlProps {
  endpoint: AdapterEndpoint<SystemTree>;
}

const outlets = [
  { key: 'chiller', title: 'Chiller' },
  { key: 'daq', title: 'DAQ' },
] as const;

const HxtleakControl = ({ endpoint }: HxtleakControlProps) => {

  const state = endpoint.data;

  return (
    <TitleCard title="Power control">
      <Row md="auto">
        {outlets.map(({ key, title }) => (
          <Col key={key} className="outlet-switch">
            <EndpointCheckbox
              type="switch"
              id={`outlet-${key}`}
              label={title}
              endpoint={endpoint}
              fullpath={`outlets/${key}/state`}
              disabled={!state?.outlets[key].enabled}
            />
          </Col>
        ))}
      </Row>
    </TitleCard>
  );
};

export default HxtleakControl;
