<?php

\defined('_JEXEC') or die;

use Joomla\CMS\Extension\PluginInterface;
use Joomla\CMS\Factory;
use Joomla\CMS\Plugin\PluginHelper;
use Joomla\DI\Container;
use Joomla\DI\ServiceProviderInterface;
use Joomla\Event\DispatcherInterface;
use WebG\Plugin\Webgbooking\Probe\Extension\Probe;

return new class () implements ServiceProviderInterface {
    public function register(Container $container): void
    {
        $container->set(PluginInterface::class, function (Container $container) {
            $plugin = new Probe($container->get(DispatcherInterface::class), (array) PluginHelper::getPlugin('webgbooking', 'probe'));
            $plugin->setApplication(Factory::getApplication());

            return $plugin;
        });
    }
};
