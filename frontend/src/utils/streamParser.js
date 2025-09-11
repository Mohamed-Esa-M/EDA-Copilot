export const parseStreamData = (data) => {
  try {
    if (typeof data === 'string') {
      // Try JSON parse first
      try {
        return JSON.parse(data);
      } catch {
        // Fallback to regex for plain text
        const runStatusMatch = data.match(/run_status=([a-z_]+)/);
        const threadIdMatch = data.match(/thread_id=([a-f0-9-]+)/);
        const issuesMatch = data.match(/issues: (.*)/);
        const generatedUpfMatch = data.match(/generated_upf: (.*)/);
        const summaryMatch = data.match(/summary: (.*)/);

        return {
          run_status: runStatusMatch ? runStatusMatch[1] : null,
          thread_id: threadIdMatch ? threadIdMatch[1] : null,
          issues: issuesMatch ? issuesMatch[1] : null,
          generated_upf: generatedUpfMatch ? generatedUpfMatch[1] : null,
          summary: summaryMatch ? summaryMatch[1] : null,
          message: data
        };
      }
    } else if (typeof data === 'object') {
      return data;
    }
  } catch (error) {
    console.error('Parse error:', error);
    return { error: error.message, raw: data };
  }
  return { error: 'Invalid data type', raw: data };
};