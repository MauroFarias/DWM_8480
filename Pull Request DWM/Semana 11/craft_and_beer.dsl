workspace "Craft and Beer" "Modelo C4 simple del sistema de ventas on-line de la cervecería." {

    !identifiers hierarchical

    model {
        cliente = person "Cliente" "Compra cervezas on-line y sigue sus pedidos."
        personal = person "Personal del local" "Administrador, cajero, encargado de despacho y dueño."

        proveedorPagos = softwareSystem "Proveedor de pagos" "Servipag o banco: cobra y avisa el resultado del pago." "Externo"
        proveedorCorreo = softwareSystem "Proveedor de correo" "Entrega boletas y avisos por correo." "Externo"

        craftBeer = softwareSystem "Craft and Beer" "Sistema de ventas on-line de botellas y growlers." {
            frontend = container "Frontend web" "Pantallas para clientes y personal." "HTML, Bootstrap y JavaScript" "Web"
            gateway = container "API Gateway" "Entrada única: rutas, sesión y roles." "Python, FastAPI"
            graphql = container "GraphQL Gateway" "Combina datos de varios servicios." "Python, Strawberry"
            auth = container "auth" "Usuarios y sesiones." "Python, FastAPI"
            clients = container "clients" "Perfil del cliente (datos cifrados)." "Python, FastAPI"
            inventory = container "inventory" "Catálogo y stock." "Python, FastAPI"
            orders = container "orders" "Pedidos, despacho y reportes." "Python, FastAPI" {
                api = component "API REST de pedidos" "Crear, consultar y anular pedidos."
                reglas = component "Reglas del pedido" "Pendiente, pagado, en despacho, entregado o anulado."
                clienteInventario = component "Cliente de inventario" "Consulta precios y reserva stock."
                clienteAvisos = component "Cliente de avisos" "Pide enviar boletas y avisos de anulación."
                tareas = component "Tareas periódicas" "Expira pedidos impagos y reintenta avisos."
                repositorio = component "Base de orders" "Pedidos, ítems y eventos." "SQL" "Base de datos"
            }
            payments = container "payments" "Pagos y webhooks del proveedor." "Python, FastAPI"
            notifications = container "notifications" "Cola de avisos por correo." "Python, FastAPI"
            baseDatos = container "PostgreSQL" "Una base de datos por servicio." "PostgreSQL" "Base de datos"
            vault = container "Vault" "Secretos de cada servicio." "HashiCorp Vault"
        }

        # Nivel 1: contexto
        cliente -> craftBeer "Compra y sigue pedidos"
        personal -> craftBeer "Administra y despacha"
        craftBeer -> proveedorPagos "Cobra los pedidos"
        craftBeer -> proveedorCorreo "Envía boletas"

        # Nivel 2: contenedores
        cliente -> craftBeer.frontend "Usa"
        personal -> craftBeer.frontend "Usa"
        craftBeer.frontend -> craftBeer.gateway "Llama al API" "HTTPS + JWT"
        proveedorPagos -> craftBeer.gateway "Avisa el resultado del pago" "Webhook firmado"
        craftBeer.gateway -> craftBeer.graphql "Consultas combinadas"
        craftBeer.gateway -> craftBeer.auth "Valida sesiones"
        craftBeer.gateway -> craftBeer.clients "Perfil"
        craftBeer.gateway -> craftBeer.inventory "Catálogo"
        craftBeer.gateway -> craftBeer.orders "Pedidos"
        craftBeer.gateway -> craftBeer.payments "Pagos"
        craftBeer.graphql -> craftBeer.orders "Lee pedidos"
        craftBeer.graphql -> craftBeer.inventory "Lee productos"
        craftBeer.payments -> craftBeer.orders "Marca pedidos pagados"
        craftBeer.payments -> proveedorPagos "Crea el cobro"
        craftBeer.orders -> craftBeer.inventory "Reserva stock"
        craftBeer.orders -> craftBeer.notifications "Pide enviar boletas"
        craftBeer.notifications -> proveedorCorreo "Envía correos"
        craftBeer.auth -> craftBeer.baseDatos "Guarda datos"
        craftBeer.orders -> craftBeer.baseDatos "Guarda datos"
        craftBeer.gateway -> craftBeer.vault "Lee sus secretos"

        # Nivel 3: componentes de orders
        craftBeer.gateway -> craftBeer.orders.api "Pedidos"
        craftBeer.orders.api -> craftBeer.orders.reglas "Aplica"
        craftBeer.orders.reglas -> craftBeer.orders.clienteInventario "Pide precios y stock"
        craftBeer.orders.reglas -> craftBeer.orders.clienteAvisos "Pide avisos"
        craftBeer.orders.reglas -> craftBeer.orders.repositorio "Guarda"
        craftBeer.orders.tareas -> craftBeer.orders.repositorio "Revisa impagos"
        craftBeer.orders.clienteInventario -> craftBeer.inventory "Reserva stock"
        craftBeer.orders.clienteAvisos -> craftBeer.notifications "Encola avisos"
    }

    views {
        systemContext craftBeer "Contexto" "Nivel 1: quién usa el sistema." {
            include *
            autolayout tb
        }

        container craftBeer "Contenedores" "Nivel 2: cómo está construido." {
            include *
            autolayout tb
        }

        component craftBeer.orders "Componentes" "Nivel 3: el servicio de pedidos por dentro." {
            include *
            autolayout tb
        }

        styles {
            element "Person" {
                shape Person
                background #f2a46b
                color #ffffff
            }
            element "Software System" {
                background #2f6db5
                color #ffffff
            }
            element "Container" {
                background #4a8bd6
                color #ffffff
            }
            element "Component" {
                background #8fb8ea
                color #000000
            }
            element "Externo" {
                background #9a9a9a
                color #ffffff
            }
            element "Web" {
                shape WebBrowser
            }
            element "Base de datos" {
                shape Cylinder
            }
        }
    }

}
