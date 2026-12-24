"""Keep DNS-rebinding protection on; deployments explicitly allow their host."""
import os
from mcp.server.transport_security import TransportSecuritySettings


def transport_security():
    hosts = ['127.0.0.1:*', 'localhost:*', '[::1]:*']
    # Render supplies this deployment hostname; never infer trust from a request.
    external_host = os.getenv('RENDER_EXTERNAL_HOSTNAME', '').strip().casefold()
    if external_host:
        hosts.append(external_host)
    hosts.extend(value.strip().casefold() for value in os.getenv('MCP_ALLOWED_HOSTS', '').split(',') if value.strip())
    origins = ['http://127.0.0.1:*', 'http://localhost:*', 'http://[::1]:*']
    origins.extend(value.strip() for value in os.getenv('MCP_ALLOWED_ORIGINS', '').split(',') if value.strip())
    if '*' in hosts or '*' in origins:
        raise ValueError('Use explicit MCP_ALLOWED_HOSTS/MCP_ALLOWED_ORIGINS, not a global wildcard')
    return TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                    allowed_hosts=hosts, allowed_origins=origins)
