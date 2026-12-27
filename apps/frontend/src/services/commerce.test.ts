import { afterEach, describe, expect, it, vi } from 'vitest';
import { streamTurn } from './commerce';

describe('streamTurn', () => {
  afterEach(() => vi.restoreAllMocks());

  it('parses SSE events split across network chunks', async () => {
    const encoder = new TextEncoder();
    const body = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('data: {"event_type":"assistant_text_'));
        controller.enqueue(
          encoder.encode(
            'delta","payload":{"delta":"Hello"}}\n\ndata: {"event_type":"turn_completed","payload":{}}\n\n',
          ),
        );
        controller.close();
      },
    });
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(body, { status: 200 }));
    const onEvent = vi.fn();
    await streamTurn(
      'credential',
      'conversation',
      'hello',
      false,
      onEvent,
      new AbortController().signal,
    );
    expect(onEvent).toHaveBeenCalledTimes(2);
    expect(onEvent).toHaveBeenCalledWith({
      event_type: 'assistant_text_delta',
      payload: { delta: 'Hello' },
    });
  });

  it('reports interrupted turns rather than retrying mutations', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('data: {"event_type":"turn_started","payload":{}}\n\n'),
    );
    await expect(
      streamTurn(
        'credential',
        'conversation',
        'hello',
        false,
        vi.fn(),
        new AbortController().signal,
      ),
    ).rejects.toThrow('connection ended');
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it('handles fragmented CRLF boundaries and sends optional reference_id', async () => {
    const encoder = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(encoder.encode('data: {"event_type":"turn_started","payload":{}}\r'));
        controller.enqueue(
          encoder.encode('\n\r\ndata: {"event_type":"turn_completed","payload":{}}\r\n\r\n'),
        );
        controller.close();
      },
    });
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(body, { status: 200 }));
    const onEvent = vi.fn();
    await streamTurn(
      'credential',
      'conversation',
      'Add 1 portion of the first one',
      false,
      onEvent,
      new AbortController().signal,
      '2026-12-27T12:00:00+00:00',
    );
    expect(onEvent).toHaveBeenCalledTimes(2);
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/chat/conversations/conversation/messages'),
      expect.objectContaining({
        body: JSON.stringify({
          content: 'Add 1 portion of the first one',
          explicit_confirm: false,
          reference_id: '2026-12-27T12:00:00+00:00',
        }),
      }),
    );
  });
});
