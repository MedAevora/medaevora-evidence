"""Optional official MCP v1 SDK, stdio only; no approval, execution or credential tools."""
def run(st):
    from mcp.server.fastmcp import FastMCP
    mcp=FastMCP('MedAevora Evidence')
    @mcp.tool()
    def metasearch_status()->dict:
        """Read local queue status; no credential or full text output."""
        return st.list()
    @mcp.tool()
    def metasearch_propose(project:str,database:str)->dict:
        """Propose a job for an already approved local strategy. Operator approval required."""
        try:
            jid=st.propose(project,database);return {'id':jid,'state':st.row(jid)['state']}
        except (ValueError,KeyError,OSError): return {'error':'local authorization or approved strategy missing'}
    mcp.run(transport='stdio')
