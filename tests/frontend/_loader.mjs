import { register } from 'node:module';

const parentURL = new URL('../../src/frontend/package.json', import.meta.url).href;
const loader = `export async function resolve(specifier, context, nextResolve) {
  try {
    return await nextResolve(specifier, context);
  } catch (error) {
    if (error.code === 'ERR_MODULE_NOT_FOUND' && !specifier.startsWith('.') && !specifier.startsWith('/') && !specifier.startsWith('node:')) {
      return nextResolve(specifier, { ...context, parentURL: ${JSON.stringify(parentURL)} });
    }
    throw error;
  }
}`;

register(`data:text/javascript,${encodeURIComponent(loader)}`);
