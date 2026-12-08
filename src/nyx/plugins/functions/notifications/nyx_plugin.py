import typing

from nyx.api.v1 import NyxPluginManager, NyxPlugin

from . import operations


@NyxPluginManager.register_plugin()
class NyxNotificationFunctions(NyxPlugin):
    """Built-in plugin providing nodes that send notifications, such as email."""

    @classmethod
    def get_type_id(cls) -> str:
        """str: plugin id."""
        return "NyxNotificationFunctions"

    @classmethod
    def get_palette_name(cls) -> str:
        """str: name of the palette section."""
        return "Notifications"

    @classmethod
    def initialize(cls) -> typing.Self:
        """Create the plugin and register a function node for every operation.

        Returns:
            typing.Self: initialized plugin.
        """
        plugin = cls()
        plugin.contents.register_function_module(operations, namespace="notifications")
        return plugin
