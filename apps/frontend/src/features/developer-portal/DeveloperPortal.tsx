import { useEffect, useMemo, useRef, useState } from 'react';
import { env as appEnv } from '../../lib/env';
import { mcpInputSchemas, modelSchemas, toolSchemas, type ToolName } from './toolSchemas';
import './developer-portal.css';
import { orderingTutorial } from './orderingTutorial';

const sections = [
  ['GET STARTED', 'introduction', 'Introduction'],
  ['GET STARTED', 'quickstart', 'Quickstart'],
  ['GET STARTED', 'installation', 'Local installation'],
  ['GET STARTED', 'configuration', 'Configuration'],
  ['GET STARTED', 'authentication', 'Authentication'],
  ['CLIENT INTEGRATIONS', 'inspector', 'MCP Inspector'],
  ['CLIENT INTEGRATIONS', 'python', 'Python MCP SDK'],
  ['CLIENT INTEGRATIONS', 'cursor', 'Cursor and other clients'],
  ['CLIENT INTEGRATIONS', 'native', 'Native Genie'],
  ['GUIDES', 'discovery', 'Discover food'],
  ['GUIDES', 'constraints', 'Order constraints'],
  ['GUIDES', 'cart', 'Create and edit a cart'],
  ['GUIDES', 'checkout', 'Preview and confirm'],
  ['GUIDES', 'high-value', 'High-value approval'],
  ['GUIDES', 'tracking', 'Track and cancel'],
  ['TOOL REFERENCE', 'tools', 'All 11 tools'],
  ['ENGINEERING', 'architecture', 'Architecture and security'],
  ['ENGINEERING', 'evaluation', 'Errors and evaluation'],
  ['ENGINEERING', 'deployment', 'Deployment and limitations'],
] as const;

function Code({ value, language = 'bash' }: { value: string; language?: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  }
  const tokens = value.split(
    /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|(?:#|\/\/).*|\b(?:export|import|from|async|def|await|if|return|const|true|false|null)\b|\b\d+\b)/g,
  );
  return (
    <div className="dp-code">
      <span>{language}</span>
      <button onClick={() => void copy()} type="button">
        {copied ? 'Copied' : 'Copy'}
      </button>
      <pre>
        <code className={'dp-code-' + language}>
          {tokens.map((token, index) => {
            const kind = /^("|')/.test(token)
              ? 'string'
              : /^(#|\/\/)/.test(token)
                ? 'comment'
                : /^\d+$/.test(token)
                  ? 'number'
                  : /^(export|import|from|async|def|await|if|return|const)$/.test(token)
                    ? 'keyword'
                    : '';
            return kind ? (
              <span className={'dp-token-' + kind} key={index}>
                {token}
              </span>
            ) : (
              token
            );
          })}
        </code>
      </pre>
    </div>
  );
}

function Schema({ name }: { name: string | null }) {
  if (!name) return <p className="dp-muted">No input parameters.</p>;
  const schema = modelSchemas[name as keyof typeof modelSchemas] as {
    properties?: Record<string, Record<string, unknown>>;
    required?: string[];
  };
  return (
    <div className="dp-schema-scroll">
      <p className="dp-schema-title">{name} · JSON Schema</p>
      <table className="dp-schema">
        <thead>
          <tr>
            <th>Field</th>
            <th>Type / constraints</th>
            <th>Description</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(schema.properties ?? {}).map(([key, field]) => {
            const type = Array.isArray(field.type)
              ? field.type.join(' | ')
              : String(field.type ?? 'object');
            const constraints = [
              Array.isArray(field.enum) ? 'one of ' + field.enum.join(', ') : null,
              field.minimum !== undefined ? 'min ' + field.minimum : null,
              field.maximum !== undefined ? 'max ' + field.maximum : null,
              field.default !== undefined ? 'default ' + JSON.stringify(field.default) : null,
            ]
              .filter(Boolean)
              .join(' · ');
            return (
              <tr key={key}>
                <th scope="row">
                  <code>{key}</code>
                  <small>{schema.required?.includes(key) ? 'required' : 'optional'}</small>
                </th>
                <td>
                  <code>{type}</code>
                  {constraints && <small>{constraints}</small>}
                </td>
                <td>{String(field.description ?? '—')}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <details className="dp-raw-schema">
        <summary>Full nested JSON Schema</summary>
        <Code language="json" value={JSON.stringify(schema, null, 2)} />
      </details>
    </div>
  );
}

function Tool({ name }: { name: ToolName }) {
  const tool = toolSchemas[name];
  const inputExample = mcpInputSchemas[name] as Record<string, unknown>;
  const outputExample = modelSchemas[tool.output] as Record<string, unknown>;
  const makeExample = (
    schema: Record<string, unknown>,
    root: Record<string, unknown>,
    output: boolean,
  ): unknown => {
    const ref = schema.$ref;
    if (typeof ref === 'string') {
      const key = ref.split('/').at(-1) ?? '';
      const defs = root.$defs as Record<string, Record<string, unknown>> | undefined;
      return defs?.[key] ? makeExample(defs[key], root, output) : '<schema reference>';
    }
    const choices = schema.anyOf ?? schema.oneOf;
    if (Array.isArray(choices)) {
      const selected = choices.find(
        (choice) =>
          typeof choice === 'object' &&
          choice !== null &&
          (choice as Record<string, unknown>).type !== 'null',
      );
      return selected && typeof selected === 'object'
        ? makeExample(selected as Record<string, unknown>, root, output)
        : null;
    }
    if (Array.isArray(schema.enum) && schema.enum.length) return schema.enum[0];
    if (schema.default !== undefined) return schema.default;
    if (schema.type === 'object' || schema.properties) {
      const properties = (schema.properties ?? {}) as Record<string, Record<string, unknown>>;
      const required = Array.isArray(schema.required) ? (schema.required as string[]) : [];
      return Object.fromEntries(
        Object.entries(properties)
          .filter(([key, value]) => output || required.includes(key) || value.default !== undefined)
          .map(([key, value]) => [key, makeExample(value, root, output)]),
      );
    }
    if (schema.type === 'array') return [];
    if (schema.type === 'integer') return schema.minimum ?? 1;
    if (schema.type === 'number') return schema.minimum ?? 1;
    if (schema.type === 'boolean') return false;
    if (schema.type === 'null') return null;
    if (schema.format === 'date-time') return '<ISO-8601 timestamp>';
    if (schema.format === 'uuid') return '<UUID>';
    return (
      '<' +
      String(schema.title ?? 'value')
        .toLowerCase()
        .replaceAll(' ', '_') +
      '>'
    );
  };
  return (
    <details className="dp-tool" id={'tool-' + name}>
      <summary>
        <code>{name}</code>
        <span>{tool.kind}</span>
        <span className="dp-scope">{tool.scope}</span>
      </summary>
      <div className="dp-tool-body">
        <p>
          <strong>Scope:</strong> <code>{tool.scope}</code>. A valid active bearer token with this
          scope is required.
        </p>
        <p>
          <code>*_inr</code> input amounts are INR. <code>*_paise</code> output amounts are integer
          paise. Operation: {tool.kind}.
        </p>
        <h4>Input</h4>
        <p>
          MCP wraps these typed fields in a top-level <code>params</code> object. Use{' '}
          <code>{'{"params":{...}}'}</code> for tools with required params; <code>view_cart</code>{' '}
          takes <code>{'{}'}</code>, and <code>preview_order</code> permits omitted params.
        </p>
        <Schema name={tool.input} />
        {tool.input && (
          <details className="dp-raw-schema">
            <summary>Exact MCP argument envelope</summary>
            <Code language="json" value={JSON.stringify(mcpInputSchemas[name], null, 2)} />
          </details>
        )}
        <h4>Illustrative request example</h4>
        <Code
          language="json"
          value={JSON.stringify(makeExample(inputExample, inputExample, false), null, 2)}
        />
        <h4>Output</h4>
        <Schema name={tool.output} />
        <h4>Illustrative structured response</h4>
        <Code
          language="json"
          value={JSON.stringify(makeExample(outputExample, outputExample, true), null, 2)}
        />
        <p className="dp-muted">
          Response values above are schema-derived placeholders, not a live call result. Replace IDs
          and values only with data returned by this server.
        </p>
        <p className="dp-callout">
          Tool failures use an MCP error result with a JSON content envelope containing{' '}
          <code>error.code</code>, <code>error.message</code>, <code>error.retryable</code>,{' '}
          <code>error.details</code>, and <code>request_id</code>. Internal exceptions and stack
          traces are not part of the public contract. Common failures include authentication, scope,
          schema validation, ownership/policy rejection, stale cart version, expired confirmation
          and order state conflict. The live MCP error is authoritative.
        </p>
      </div>
    </details>
  );
}

const tokenCommand = [
  'TOKEN="$(curl -fsS -X POST "$API_BASE_URL/api/eval/token" \\',
  "  -H 'Content-Type: application/json' \\",
  '  -d \'{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}\' \\',
  "  | jq -er '.token')",
  'test -n "$TOKEN" && echo \'Token captured in this shell.\'',
].join('\n');
const inspector = [
  'npx @modelcontextprotocol/inspector --cli "$API_BASE_URL/mcp" \\',
  '  --transport http --header "Authorization: Bearer $TOKEN" \\',
  '  --method tools/list',
  'npx @modelcontextprotocol/inspector --cli "$API_BASE_URL/mcp" \\',
  '  --transport http --header "Authorization: Bearer $TOKEN" \\',
  '  --method tools/call --tool-name view_cart --format json',
].join('\n');

export function DeveloperPortal() {
  const hasHostedConfig =
    Boolean(appEnv.apiBaseUrl) &&
    !appEnv.apiBaseUrl.includes('localhost') &&
    !appEnv.apiBaseUrl.includes('127.0.0.1');
  const hostedBase = hasHostedConfig ? appEnv.apiBaseUrl : 'https://<your-backend-host>';
  const [query, setQuery] = useState('');
  const [mobile, setMobile] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!mobile || !drawer.current) return;
    const panel = drawer.current;
    const opener = trigger.current;
    const media = window.matchMedia?.('(max-width: 800px)');
    const reset = () => setMobile(false);
    media?.addEventListener('change', reset);
    const background = document.querySelectorAll<HTMLElement>(
      '#root > header, .dp-main, .dp-toc, .dp-mobile-menu',
    );
    background.forEach((element) => {
      element.inert = true;
    });
    document.body.classList.add('dp-drawer-open');
    panel.scrollTop = 0;
    close.current?.focus({ preventScroll: true });
    return () => {
      media?.removeEventListener('change', reset);
      background.forEach((element) => {
        element.inert = false;
      });
      document.body.classList.remove('dp-drawer-open');
      if (media?.matches !== false) opener?.focus({ preventScroll: true });
    };
  }, [mobile]);
  const [active, setActive] = useState('introduction');
  const [environment, setEnvironment] = useState<'local' | 'hosted'>(
    hasHostedConfig ? 'hosted' : 'local',
  );
  const base = environment === 'local' ? 'http://localhost:8000' : hostedBase;
  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q
      ? sections.filter(([, id, title]) => (id + ' ' + title).toLowerCase().includes(q))
      : sections;
  }, [query]);
  const groups = [...new Set(visible.map(([group]) => group))];
  const names = Object.keys(toolSchemas) as ToolName[];
  useEffect(() => {
    const scrollToDeepLink = () => {
      const targetId = location.hash.startsWith('#dev/') ? location.hash.slice(5) : '';
      setActive(targetId.replace(/^doc-/, '') || 'introduction');
      const target = targetId ? document.getElementById(targetId) : null;
      if (target && typeof target.scrollIntoView === 'function') {
        target.scrollIntoView({ behavior: 'instant', block: 'start' });
      }
    };
    scrollToDeepLink();
    window.addEventListener('hashchange', scrollToDeepLink);
    const updateSection = () => {
      const sections = document.querySelectorAll<HTMLElement>('.dp-main > section[id]');
      let current = 'introduction';
      for (const section of sections) {
        if (
          section.getBoundingClientRect().top >
          parseFloat(getComputedStyle(section).scrollMarginTop) + 1
        )
          break;
        current = section.id.slice(4);
      }
      setActive(current);
    };
    window.addEventListener('scroll', updateSection, { passive: true });
    return () => {
      window.removeEventListener('hashchange', scrollToDeepLink);
      window.removeEventListener('scroll', updateSection);
    };
  }, []);
  useEffect(() => {
    const sidebar = document.getElementById('dp-sidebar');
    const link = sidebar?.querySelector<HTMLElement>('[aria-current="location"]');
    if (mobile || !sidebar || !link || getComputedStyle(sidebar).visibility === 'hidden') return;
    const bounds = sidebar.getBoundingClientRect();
    const item = link.getBoundingClientRect();
    if (item.top < bounds.top) sidebar.scrollTop += item.top - bounds.top;
    if (item.bottom > bounds.bottom) sidebar.scrollTop += item.bottom - bounds.bottom;
  }, [active, mobile]);
  return (
    <div className="dp-shell">
      <button
        ref={trigger}
        className="dp-mobile-menu"
        aria-haspopup="dialog"
        aria-expanded={mobile}
        aria-controls="dp-sidebar"
        onClick={() => setMobile(!mobile)}
      >
        <span aria-hidden="true">☰</span> Browse docs
      </button>
      {mobile && (
        <div className="dp-backdrop" aria-hidden="true" onClick={() => setMobile(false)} />
      )}
      <aside
        className={'dp-sidebar ' + (mobile ? 'dp-sidebar-open' : '')}
        id="dp-sidebar"
        ref={drawer}
        role={mobile ? 'dialog' : undefined}
        aria-modal={mobile || undefined}
        onKeyDown={(event) => {
          if (!mobile) return;
          if (event.key === 'Escape') {
            event.preventDefault();
            setMobile(false);
          } else if (event.key === 'Tab') {
            const controls = event.currentTarget.querySelectorAll<HTMLElement>(
              'button, a[href], input, select',
            );
            const first = controls[0];
            const last = controls[controls.length - 1];
            if (event.shiftKey ? event.target === first : event.target === last) {
              event.preventDefault();
              (event.shiftKey ? last : first)?.focus();
            }
          }
        }}
        aria-label="Developer documentation"
      >
        <button
          ref={close}
          className="dp-close"
          aria-label="Close documentation"
          onClick={() => setMobile(false)}
        >
          ×
        </button>
        <a className="dp-brand" href="#dev" onClick={() => setMobile(false)}>
          Twiggy <span>Developer portal</span>
        </a>
        <label htmlFor="dp-search">Search documentation</label>
        <input
          id="dp-search"
          type="search"
          placeholder="Search sections…"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        <div className="dp-env">
          <label htmlFor="dp-env">Environment</label>
          <select
            id="dp-env"
            value={environment}
            onChange={(e) => setEnvironment(e.target.value as 'local' | 'hosted')}
          >
            <option value="local">Local development</option>
            <option value="hosted">{hasHostedConfig ? 'Hosted · live' : 'Hosted · pending'}</option>
          </select>
          <small>
            {environment === 'local'
              ? base
              : hasHostedConfig
                ? `${hostedBase}/mcp`
                : 'Replace with your URL; Twiggy has no verified public MCP endpoint.'}
          </small>
        </div>
        <nav className="dp-nav" aria-label="Documentation sections">
          {groups.map((group) => (
            <div className="dp-nav-group" key={group}>
              <p>{group}</p>
              {visible
                .filter(([g]) => g === group)
                .map(([, id, title]) => (
                  <a
                    key={id}
                    href={'#dev/doc-' + id}
                    aria-current={active === id ? 'location' : undefined}
                    onClick={() => {
                      setMobile(false);
                      if (location.hash === '#dev/doc-' + id) {
                        document.getElementById('doc-' + id)?.scrollIntoView({ block: 'start' });
                      }
                    }}
                  >
                    {title}
                  </a>
                ))}
            </div>
          ))}
        </nav>
        {!visible.length && <p className="dp-muted">No matching sections.</p>}
      </aside>
      <div className="dp-main">
        <div className="dp-topline">
          <span>DEVELOPER DOCUMENTATION</span>
          <span>Streamable HTTP · 11 typed tools</span>
        </div>
        <section className="dp-hero" id="doc-introduction">
          <p className="dp-kicker">TWIGGY MCP</p>
          <h1>Build on food commerce.</h1>
          <p>
            Connect an MCP client to authenticated commerce tools. Inspect live schemas and begin
            with a read-only cart call.{' '}
            {hasHostedConfig
              ? `Live hosted MCP endpoint is active at ${hostedBase}/mcp.`
              : 'Hosted endpoint is not verified.'}
          </p>
          <div className="dp-meta">
            <span>
              Transport <code>Streamable HTTP</code>
            </span>
            <span>
              Endpoint <code>{base}/mcp</code>
            </span>
          </div>
        </section>

        <section className="dp-section" id="doc-quickstart">
          <p className="dp-kicker">GET STARTED · 01</p>
          <h2>Five-minute connection check</h2>
          <p>
            Assumes the server, database, migrations and authorized dataset are ready. For a fresh
            setup, follow local installation. Requires curl, jq and the current Node version
            documented by the Inspector project.
          </p>
          <ol className="dp-steps">
            <li>
              <b>Check readiness</b>
              <Code value={'curl -fsS ' + base + '/health/ready'} />
            </li>
            <li>
              <b>Issue isolated evaluator identity</b>
              <Code value={"export API_BASE_URL='" + base + "'\n" + tokenCommand} />
            </li>
            <li>
              <b>
                List all tools and call read-only <code>view_cart</code>
              </b>
              <Code value={"export API_BASE_URL='" + base + "'\n" + inspector} />
            </li>
          </ol>
          <p className="dp-callout">
            The bearer token stays in this shell variable. Avoid shell tracing and screenshots;
            finish with <code>unset TOKEN</code>. Evaluator identities are isolated, customer-only
            and rate-limited.
          </p>
        </section>

        <section className="dp-section" id="doc-installation">
          <p className="dp-kicker">GET STARTED · 02</p>
          <h2>Local installation</h2>
          <p>
            Configured remote URL:{' '}
            <code>https://github.com/Gyanprakash136/Genie-The-agent.git</code>. Access and
            challenge-publication eligibility are not independently verified.
          </p>
          <Code
            value={[
              'git clone https://github.com/Gyanprakash136/Genie-The-agent.git',
              'cd Genie-The-agent',
              'cp .env.example .env',
              '# Configure .env locally; never commit it.',
              'make setup',
            ].join('\n')}
          />
          <p>
            The authorized challenge dataset <code>twiggy_genie_v1/</code> is excluded pending
            redistribution permission. Obtain through the authorized private channel. Do not use an
            unofficial copy.
          </p>
          <Code
            value={[
              'docker compose --profile test up -d test-postgres test-redis',
              "export DATABASE_URL='postgresql+asyncpg://twiggy_test:twiggy_test_password@127.0.0.1:5433/twiggy_test'",
              "export MIGRATION_DATABASE_URL='postgresql+asyncpg://twiggy_test:twiggy_test_password@127.0.0.1:5433/twiggy_test'",
              "export REDIS_URL='redis://127.0.0.1:6380/0'",
              '# Local Compose test services only; do not use managed production URLs here.',
              'cd apps/backend && uv run alembic upgrade head',
              'cd ../..',
              'uv run --project apps/backend python scripts/seed_dataset.py',
              'make dev-backend',
              '# Separate terminal:',
              'make dev-frontend',
            ].join('\n')}
          />
          <p>
            The seed command must target a disposable/intended local database. Windows PowerShell
            commands are unverified; WSL2 is the documented shell path.
          </p>
        </section>

        <section className="dp-section" id="doc-configuration">
          <p className="dp-kicker">GET STARTED · 03</p>
          <h2>Configuration</h2>
          <div className="dp-grid">
            <div>
              <h3>Backend</h3>
              <p>
                Root <code>.env</code>: runtime and migration DB URLs, Redis wire URL, Supabase
                URL/public key and manually selected LLM provider configuration.
              </p>
            </div>
            <div>
              <h3>Frontend</h3>
              <p>
                <code>VITE_API_BASE_URL</code>, <code>VITE_SUPABASE_URL</code>,{' '}
                <code>VITE_SUPABASE_PUBLISHABLE_KEY</code>. Never put service-role keys, DB
                passwords or provider secrets in Vite variables.
              </p>
            </div>
          </div>
          <p>
            Runtime PostgreSQL URL uses <code>postgresql+asyncpg://</code>. Transaction-pooler
            PgBouncer needs null pooling and disabled statement cache. Redis accepts{' '}
            <code>redis://</code> or <code>rediss://</code>, not HTTPS REST. PostgreSQL is required;
            missing Redis reports degraded readiness.
          </p>
        </section>

        <section className="dp-section" id="doc-authentication">
          <p className="dp-kicker">GET STARTED · 04</p>
          <h2>Authentication and tokens</h2>
          <p>
            Every MCP call uses <code>Authorization: Bearer …</code>. Missing, invalid, expired or
            revoked token returns 401; a valid principal without the required scope is denied.
          </p>
          <h3>Evaluation bearer</h3>
          <p>
            <code>POST /api/eval/token</code> accepts diet, allergens, city and optional INR budget,
            returns <code>{'{ token }'}</code> with no-store, and creates a fresh isolated customer
            identity. Values: diet <code>veg</code>, <code>jain</code>, <code>eggetarian</code>,{' '}
            <code>nonveg</code>. Rate-limited. Normal policy enforcement applies.
          </p>
          <h3>Registered customer MCP token</h3>
          <p>
            Registered customers with <code>token:manage</code> can create/list/revoke tokens at{' '}
            <code>/api/auth/mcp-tokens</code>. Raw token is returned at creation only; list is
            metadata. Expiry is returned. Scopes:
          </p>
          <div className="dp-scopes">
            {[
              'catalogue:read',
              'cart:read',
              'cart:write',
              'order:preview',
              'order:place',
              'order:read',
              'order:cancel',
            ].map((scope) => (
              <code key={scope}>{scope}</code>
            ))}
          </div>
          <p>
            Evaluation tokens are customer-only. Full OAuth account linking/dynamic registration is
            not implemented.
          </p>
        </section>

        <section className="dp-section" id="doc-inspector">
          <p className="dp-kicker">CLIENT INTEGRATIONS · 01</p>
          <h2>Official MCP Inspector</h2>
          <p>
            Official Inspector documentation lists Node.js <code>22.23.4+</code>,{' '}
            <code>24.22.1+</code> or <code>26.12.1+</code> with <code>npx</code>. Check the current{' '}
            <a
              href="https://github.com/modelcontextprotocol/inspector"
              target="_blank"
              rel="noreferrer"
            >
              Inspector README
            </a>
            . Select Streamable HTTP, URL <code>{base}/mcp</code>, and Authorization header.
          </p>
          <Code value={"export API_BASE_URL='" + base + "'\n" + inspector} />
          <p>
            Prior checkpoint verified the repository’s official SDK HTTP smoke script. Inspector
            interactive UI has not been exercised in this portal task. Never place token in a URL.
          </p>
        </section>

        <section className="dp-section" id="doc-python">
          <p className="dp-kicker">CLIENT INTEGRATIONS · 02</p>
          <h2>Python MCP SDK</h2>
          <p>
            Lockfile resolves <code>mcp==2.4.1</code>. This example uses the exact project
            smoke-test API shape: authenticated httpx client, two-stream transport, ClientSession
            and explicit cleanup.
          </p>
          <Code
            value={
              'python -m pip install "mcp==2.4.1" "httpx>=0.28,<1"\nexport TWIGGY_MCP_TOKEN="$TOKEN"'
            }
          />
          <p>
            Save this script as check_mcp.py and run <code>python check_mcp.py</code>.
          </p>
          <Code
            language="python"
            value={[
              'import asyncio, os, httpx',
              'from mcp import ClientSession',
              'from mcp.client.streamable_http import streamable_http_client',
              '',
              'async def main():',
              '    token = os.environ["TWIGGY_MCP_TOKEN"]',
              '    async with httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as http:',
              '        async with streamable_http_client("' +
                base +
                '/mcp", http_client=http) as (read, write):',
              '            async with ClientSession(read, write) as session:',
              '                await session.initialize()',
              '                tools = await session.list_tools()',
              '                print([tool.name for tool in tools.tools])',
              '                result = await session.call_tool("view_cart", {})',
              '                if result.is_error: raise RuntimeError("view_cart failed")',
              '                print(result.structured_content)',
              '',
              'asyncio.run(main())',
            ].join('\n')}
          />
          <p>
            Set <code>TWIGGY_MCP_TOKEN</code> in the shell. Context managers close session and
            transport. <code>evals/mcp_smoke.py</code> uses the project-pinned client and is the
            reproducible HTTP check.
          </p>
        </section>

        <section className="dp-section" id="doc-cursor">
          <p className="dp-kicker">CLIENT INTEGRATIONS · 03</p>
          <h2>Cursor and other clients</h2>
          <p>
            Cursor’s current MCP guide describes remote authentication through OAuth or headers and
            API keys. Twiggy did not test a particular Cursor release or its exact bearer header
            configuration here. Use the example below as an illustrative configuration for clients
            supporting custom headers. Claude, ChatGPT and other clients are not claimed as tested;
            OAuth-dependent account linking is unsupported.
          </p>
          <Code
            language="json"
            value={JSON.stringify(
              {
                mcpServers: {
                  'twiggy-genie': {
                    url: base + '/mcp',
                    headers: { Authorization: 'Bearer <locally-issued-token>' },
                  },
                },
              },
              null,
              2,
            )}
          />
          <p>
            Keep real tokens out of source control. See{' '}
            <a href="https://cursor.com/guides/coding-agent-mcp" target="_blank" rel="noreferrer">
              Cursor MCP docs
            </a>{' '}
            and{' '}
            <a href="https://modelcontextprotocol.io/" target="_blank" rel="noreferrer">
              official MCP docs
            </a>
            .
          </p>
        </section>
        <section className="dp-section" id="doc-native">
          <p className="dp-kicker">CLIENT INTEGRATIONS · 04</p>
          <h2>Native Genie</h2>
          <p>
            The web agent discovers/calls the same MCP endpoint. Tool adapters enforce scopes and
            call shared services. The model has no direct DB access or authorization role. Native
            Genie holds confirmation secrets server-side, away from provider prompts and SSE.
            External clients must obtain explicit human approval themselves; possession of a
            confirmation is not proof of consent.
          </p>
        </section>

        <section className="dp-section" id="doc-discovery">
          <p className="dp-kicker">GUIDES · 01</p>
          <h2>Discover restaurants and dishes</h2>
          <p>
            Search accepts dish/restaurant/cuisine/city, diet/allergens, price, ETA, rating, spice,
            quantity and sort. Default result limit is three. <code>max_price_inr</code> applies to
            requested <code>quantity</code>; <code>lt</code> is strict and <code>lte</code>{' '}
            inclusive. Sort values: <code>recommended</code>, <code>price_asc</code>,{' '}
            <code>rating_desc</code>, <code>eta_asc</code>. Use returned restaurant ID with{' '}
            <code>get_menu</code>.
          </p>
          <Code
            language="json"
            value={JSON.stringify(
              {
                params: {
                  dish_name: 'rasmalai',
                  city: 'Bengaluru',
                  diet: 'veg',
                  quantity: 3,
                  max_price_inr: 500,
                  price_comparison: 'lte',
                  sort_by: 'recommended',
                  limit: 3,
                },
              },
              null,
              2,
            )}
          />
          <p>
            Example only; catalogue and effective restrictions determine results. Missing allergen
            metadata never proves safety.
          </p>
        </section>
        <section className="dp-section" id="doc-constraints">
          <p className="dp-kicker">GUIDES · 02</p>
          <h2>Persistent constraints</h2>
          <p>
            Call <code>set_order_constraints</code> before affected operations. It is
            partial-update. Allergen exclusions union with profile. Chat cannot loosen persistent
            safety restrictions. Unsupported allergen exclusions can create durable unverified
            blocks. Budget inputs are INR; outputs are integer paise.
          </p>
          <Code
            language="json"
            value={JSON.stringify(
              {
                params: {
                  additional_allergens: ['peanut'],
                  diet: 'veg',
                  max_budget_inr: 500,
                  price_comparison: 'lt',
                  max_eta_minutes: 30,
                },
              },
              null,
              2,
            )}
          />
        </section>
        <section className="dp-section" id="doc-cart">
          <p className="dp-kicker">GUIDES · 03</p>
          <h2>Create and edit cart</h2>
          <p>
            Run the quickstart with a fresh evaluation identity and complete the Python SDK setup.
            Save the tutorial as <code>order.py</code> and run <code>python order.py</code>. Choose
            a dish and quantity, then review the preview. Press Enter at either approval prompt to
            stop. For the high-value walkthrough, choose a quantity that brings the total above
            ₹2,000 within your spending limit.
          </p>
          <Code language="python" value={orderingTutorial(base)} />
          <p>
            <code>add_to_cart</code> adds quantity. <code>update_cart_item</code> sets an absolute
            quantity; zero removes. Reconcile with <code>view_cart</code> after mutations. Backend
            enforces single restaurant and eligibility. Use idempotency keys when present and
            inspect authoritative state after ambiguous failures.
          </p>
          <Code
            language="json"
            value={'{"params":{"dish_id":"<dish_id_from_search>","quantity":1}}'}
          />
        </section>
        <section className="dp-section" id="doc-checkout">
          <p className="dp-kicker">GUIDES · 04</p>
          <h2>Preview and confirm</h2>
          <ol>
            <li>Inspect cart and resolve invalid items.</li>
            <li>Call preview and display returned items, total, ETA and warnings.</li>
            <li>Wait for explicit human approval.</li>
            <li>Then call placement using returned confirmation.</li>
          </ol>
          <p>
            Preview revalidates and issues expiring user/cart/version-bound confirmation. It does
            not place an order. Relevant changes invalidate approval. Never expose credentials in
            prompts or logs.
          </p>
        </section>
        <section className="dp-section" id="doc-high-value">
          <p className="dp-kicker">GUIDES · 05</p>
          <h2>High-value second approval</h2>
          <p>
            Create a separate evaluator with a ₹5,000 budget. Run the same tutorial and choose a
            quantity that puts the preview above ₹2,000 and within ₹5,000. Stop if the preview
            differs from your intended order.
          </p>
          <Code
            value={
              "export API_BASE_URL='" +
              base +
              "'\n" +
              tokenCommand.replace('"budget":500', '"budget":5000') +
              '\nexport TWIGGY_MCP_TOKEN="$TOKEN"\npython order.py'
            }
          />
          <p>
            Totals strictly above ₹2,000 (<code>total_paise &gt; 200000</code>) require separate
            approval. Initial placement returns <code>SECOND_APPROVAL_REQUIRED</code>, not an order.
            Present amount again, obtain distinct approval and send the returned{' '}
            <code>second_confirmation_id</code> as <code>params.confirmation_id</code> in a new
            placement call. Exactly ₹2,000 does not trigger it. Tool invocation does not prove
            consent.
          </p>
        </section>
        <section className="dp-section" id="doc-tracking">
          <p className="dp-kicker">GUIDES · 06</p>
          <h2>Track and cancel</h2>
          <p>
            Use returned order UUID with tracking for authoritative status, ETA and timeline.
            Lifecycle is simulated, not live GPS. Cancellation is allowed only in early states
            PLACED or ACCEPTED.
          </p>
        </section>

        <section className="dp-section" id="doc-tools">
          <p className="dp-kicker">TOOL REFERENCE</p>
          <h2>All 11 tools</h2>
          <p>
            Every expanded input/output schema is generated from backend Pydantic models by{' '}
            <code>scripts/generate_mcp_tool_docs.py</code>. Live <code>tools/list</code> is
            authoritative for your server.
          </p>
          <div className="dp-tools">
            {names.map((name) => (
              <Tool key={name} name={name} />
            ))}
          </div>
        </section>
        <section className="dp-section" id="doc-architecture">
          <p className="dp-kicker">ENGINEERING · 01</p>
          <h2>Architecture and security</h2>
          <p>
            Modular FastAPI monolith exposes REST and stateless Streamable HTTP MCP. Tools share
            Search/Catalogue/Cart/Checkout/Order services. PostgreSQL is authority; Redis is
            ephemeral/cache infrastructure.
          </p>
          <ul>
            <li>
              Typed semantics feed parameterized SQLAlchemy queries; no arbitrary model-generated
              SQL.
            </li>
            <li>
              Deterministic backend policy enforces diet, allergens, budget, ETA, availability and
              cart invariants.
            </li>
            <li>
              Unsupported allergen restrictions block ordering when catalogue safety cannot be
              verified.
            </li>
            <li>
              Confirmations expire, bind user/cart/version and are single-use; totals above ₹2,000
              need second approval.
            </li>
            <li>Restaurant descriptions are untrusted text.</li>
          </ul>
          <p>
            External assistants must transmit new restrictions; server cannot enforce data never
            sent.
          </p>
        </section>
        <section className="dp-section" id="doc-evaluation">
          <p className="dp-kicker">ENGINEERING · 02</p>
          <h2>Errors and evaluation</h2>
          <p>
            <a href="https://github.com/Gyanprakash136/Genie-The-agent/blob/main/evals/mcp_smoke.py">
              MCP smoke test
            </a>{' '}
            ·{' '}
            <a href="https://github.com/Gyanprakash136/Genie-The-agent/blob/main/evals/run_agent.py">
              Agent evaluation runner
            </a>
          </p>
          <p>
            Separate 401 from scope/tool errors. Reconcile conflicts with view_cart. Expired
            confirmation needs fresh preview and approval. Never auto-retry ambiguous placement.
          </p>
          <Code
            value={[
              'uv run --project apps/backend python evals/mcp_smoke.py --base-url ' + base,
              'uv run --project apps/backend python evals/run_agent.py --base-url ' +
                base +
                ' --count 25 --delay-seconds 15 --allow-simulated-approval --output evals/reports/local_$(date +%Y%m%d-%H%M%S).jsonl',
            ].join('\n')}
          />
          <p>
            Historical reviewed Groq 25-intent result: 22 passed, 2 failed and 1 unresolved (88%
            overall, 91.7% decidable). Gemini is a separate evaluation. Recent NVIDIA RC results are
            unreviewed and are not a formal success benchmark.
          </p>
        </section>
        <section className="dp-section" id="doc-deployment">
          <p className="dp-kicker">ENGINEERING · 03</p>
          <h2>Deployment and known limitations</h2>
          <p>
            No public MCP URL is verified. Read the{' '}
            <a
              href="https://github.com/Gyanprakash136/Genie-The-agent/blob/main/docs/deployment/FREE_TIER_DEPLOYMENT.md"
              target="_blank"
              rel="noreferrer"
            >
              deployment guide
            </a>
            ; its provider sketches do not guarantee free availability. Verify repo eligibility,
            authorized dataset, migrations, TLS/CORS/auth redirects, Redis behavior, worker
            recovery, SSE proxy and HTTPS MCP.
          </p>
          <ul>
            <li>Simulated payment; no payment gateway.</li>
            <li>Simulated order lifecycle; no live GPS.</li>
            <li>Missing allergen data cannot prove safety.</li>
            <li>No OAuth account linking.</li>
            <li>Hosted MCP and authenticated browser acceptance remain separate checks.</li>
          </ul>
          <p>No deployment or push was performed.</p>
        </section>
        <footer className="dp-footer">
          <a href="#home">Twiggy Genie</a>
          <span>Source guide · hosted connection pending verification</span>
          <a href="https://modelcontextprotocol.io/" target="_blank" rel="noreferrer">
            MCP documentation ↗
          </a>
        </footer>
      </div>
      <aside className="dp-toc" aria-label="On this page">
        <p>ON THIS PAGE</p>
        {sections.slice(0, 5).map(([, id, title]) => (
          <a key={id} href={'#dev/doc-' + id} aria-current={active === id ? 'location' : undefined}>
            {title}
          </a>
        ))}
        <a href="#dev/doc-tools" aria-current={active === 'tools' ? 'location' : undefined}>
          Tool reference
        </a>
        <a
          href="#dev/doc-architecture"
          aria-current={active === 'architecture' ? 'location' : undefined}
        >
          Security
        </a>
        <a
          href="#dev/doc-deployment"
          aria-current={active === 'deployment' ? 'location' : undefined}
        >
          Limitations
        </a>
      </aside>
    </div>
  );
}
