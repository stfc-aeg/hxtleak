import { Col, Container, Row } from 'react-bootstrap';
import { OdinApp, OdinEventLog, useAdapterEndpoint } from '@dssg/odin-react';

import HxtleakControl from './components/HxtleakControl';
import HxtleakSystemStatus from './components/HxtleakSystemStatus';
import HxtleakFrontendStatus from './components/HxtleakFrontendStatus';
import HxtleakLinkStatus from './components/HxtleakLinkStatus';
import type { SystemTree } from './types';

import './App.css';

const endpoint_url = import.meta.env.VITE_ENDPOINT_URL ?? '';

const App = () => {

  const system_endpoint = useAdapterEndpoint<SystemTree>('hxtleak/system', endpoint_url, 500);
  const event_endpoint = useAdapterEndpoint('hxtleak/event_log', endpoint_url);

  const state = system_endpoint.data;

  return (
    <OdinApp title="HEXITEC Leak Detector">
      <Container fluid className="hxtleak">
        <Row>
          <Col>
            <HxtleakControl endpoint={system_endpoint} />
          </Col>
          <Col>
            <HxtleakSystemStatus state={state} />
          </Col>
        </Row>
        <Row>
          <Col>
            <HxtleakFrontendStatus state={state} />
          </Col>
          <Col>
            <HxtleakLinkStatus state={state} />
          </Col>
        </Row>
        <Row>
          <Col>
            <OdinEventLog endpoint={event_endpoint} path="events" events={[]} refreshRate={1000} />
          </Col>
        </Row>
      </Container>
    </OdinApp>
  );
};

export default App;
