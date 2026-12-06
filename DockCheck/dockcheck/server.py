from mcp.server.fastmcp import FastMCP

from .models import Delivery, Result
from .reconcile import reconcile

mcp = FastMCP("DockCheck")


@mcp.tool(annotations={"readOnlyHint": True, "idempotentHint": True, "openWorldHint": False})
def reconcile_delivery(delivery: Delivery) -> Result:
    """Reconcile arriving package labels with one purchase order and its prior receipts."""
    return reconcile(delivery)


if __name__ == "__main__":
    mcp.run(transport="stdio")
