/** La aplicación de siempre, con un servidor de mentira en el propio navegador. */
import { createRoot } from 'react-dom/client';
import { AxiosError, type AxiosResponse } from 'axios';
import '../src/index.css';
import App from '../src/App.tsx';
import { apiClient } from '../src/services/api';
import datos from './datos.json';
import { DemoFrame } from './DemoFrame';
import { createServer, type Recorded } from './servidor';

const request = createServer(datos as unknown as Recorded);

apiClient.defaults.adapter = async (config): Promise<AxiosResponse> => {
  await new Promise((done) => setTimeout(done, 120)); // como si hubiera un servidor: se ven los botones trabajando
  const [path, query] = config.url!.split('?');
  const params = new URLSearchParams(query);
  for (const [name, value] of Object.entries(config.params ?? {})) params.set(name, String(value));
  const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data;
  const { status, data } = request(config.method!.toUpperCase(), path, body, params);
  // Una copia: la página no debe poder cambiar lo que hay en el servidor
  const response = { status, data: structuredClone(data), statusText: '', headers: {}, config };
  if (status < 400) return response;
  throw new AxiosError(`Error ${status}`, AxiosError.ERR_BAD_REQUEST, config, null, response);
};

createRoot(document.getElementById('root')!).render(
  <DemoFrame>
    <App />
  </DemoFrame>
);
